# Allocators & Memory

Abyss manages memory in two layers: the scoped `Arena` for phase-oriented allocation, and the raw `std/mem` primitives it is built on. Both are explicit, so you always know when memory is reserved and when it is released.

```abyss
Arena :: import("std").alloc.Arena

Point :: struct {
    x i32
    y i32
}

main :: fn() {
    arena := Arena.new(32768)

    point := arena.alloc(info(Point).size) as &Point
    point.x = 100
    point.y = 200
    print(point.x + point.y)

    arena.destroy()
}
```

---

## 1. `Arena`

`Arena` hands out memory by advancing an offset inside a chain of chunks. A bump allocation is a pointer add; freeing the whole arena walks the chunk list once. Everything allocated from one arena is contiguous, which keeps caches warm.

```abyss
Arena :: import("std").alloc.Arena

main :: fn() {
    arena := Arena.new(4096)
    bytes := arena.alloc(64)
    bytes[0] = 7
    print(bytes[0])
    arena.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(default_chunk_size u64) Arena` | Start with one chunk backed by `OsAlloc`. |
| `new_in` | `fn(backing &A: type, default_chunk_size u64) Arena` | Start with one chunk backed by `backing`. |
| `from_alloc` | `fn(backing Allocator, default_chunk_size u64) Arena` | Start with one chunk backed by a type-erased `Allocator`. |
| `alloc` | `fn(self &Self, s u64) &u8` | Bump-allocate `s` bytes, 8-byte aligned. |
| `realloc` | `fn(self &Self, old_ptr &u8, old_size u64, new_size u64) &u8` | Grow the most recent allocation in place when possible, otherwise allocate and copy. |
| `reset` | `fn(self &Self)` | Rewind every chunk to zero for reuse; keeps the memory. |
| `destroy` | `fn(self &Self)` | Free every chunk through `self.backing`. |

Fields are `backing Allocator`, `current &ArenaChunk`, and `default_chunk_size u64`. A chunk carries `next_chunk`, `memory`, `offset`, and `cap`; `ArenaChunk.size()` is `32` bytes.

`alloc` returns uninitialized bytes. Cast to `&T` for typed storage, and initialize before reading — the arena does not zero memory for you:

```abyss
Arena :: import("std").alloc.Arena

main :: fn() {
    arena := Arena.new(4096)
    count := 100
    buffer := arena.alloc(count * info(i64).size) as &i64

    i: u64 = 0
    while i < count {
        buffer[i] = i as i64
        i = i + 1
    }
    print(buffer[99])
    arena.destroy()
}
```

There is no `alloc_type` or `alloc_slice`; multiply the element size and cast. `realloc` knows how to extend the last allocation in place, which is the pattern behind `List` growth.

### Scoped Lifecycle

```abyss
Arena :: import("std").alloc.Arena

handle_request :: fn() {
    scratch := Arena.new(65536)
    -- allocate strings, buffers, and parsed values
    scratch.destroy()
}

main :: fn() {
    handle_request()
}
```

One `destroy` releases everything the request allocated, regardless of how many allocations were made. For a long-lived loop, `reset()` reclaims the space each iteration without returning it to the OS:

```abyss
Arena :: import("std").alloc.Arena

main :: fn() {
    frame_arena := Arena.new(1 << 20)
    frame := 0
    while frame < 100 {
        scratch := frame_arena.alloc(4096)
        scratch[0] = frame as u8
        frame_arena.reset()
        frame = frame + 1
    }
    frame_arena.destroy()
}
```

## 2. Raw Memory (`std/mem`)

`std/mem` is the thin layer over the platform heap. The collections and `Arena` use it internally; call it directly only when you need a specific allocation lifetime.

```abyss
mem :: import("std").mem

main :: fn() {
    buffer := mem.malloc(1024)
    mem.mem_set(buffer, 0, 1024)
    buffer[0] = 42
    print(buffer[0])
    mem.free(buffer)
}
```

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `malloc` | `extern fn(size u64) &u8` | Reserve uninitialized bytes. |
| `free` | `extern fn(ptr &u8)` | Release a previous allocation. |
| `realloc` | `extern fn(ptr &u8, size u64) &u8` | Resize an existing allocation. |
| `mem_copy` | `fn(dest &u8, src &u8, count u64)` | Byte copy. |
| `mem_set` | `fn(dest &u8, val u8, count u64)` | Fill with a byte. |
| `mem_zero` | `fn(dest &u8, count u64)` | Write zero to the first `count` bytes with `mem_set`. |
| `mem_eq` | `fn(a, b &u8, count u64) bool` | Compare `count` bytes, stopping at the first mismatch. |
| `mem_move` | `fn(dest &u8, source &u8, count u64)` | Copy bytes, allowing overlap. |

Provide valid ranges for the entire count. Zero-length operations touch no memory and `mem_eq` returns true in that case. The [linked examples](../../pods/seal/examples/functions/) check the zero-fill call and early return on unequal bytes.

## 3. Choosing a Strategy

| Use case | Choice | Why |
| :--- | :--- | :--- |
| Phase, request, or pass | `Arena` | Near-constant allocation, single-point cleanup. |
| Per-frame work | `Arena` with `reset()` | No new allocations after warmup. |
| A growing list or map | `List` / `Map` / `Set` | Carry a 16-byte dual-vtable `Allocator` (`Set` wraps `Map(T, unit)`). |
| One long-lived object | `malloc` / a dedicated `Arena` | Match the object's lifetime. |
| Text building | `String` over an arena | Reuses one arena for many fragments. |
| Graphs with cycles and independent lifetimes | `GC` | Reclaims unreachable objects without moving survivors. |

## 4. Optional collection with `std/alloc/gc`

```abyss
Node :: struct {
    next &Node
    value u64
}

main :: fn() {
    heap := GC.new()
    root := heap.create(Node)
    root.value = 42
    root.next = root
    _ := heap.collect()
    print(root.next.value)
    heap.destroy()
}
```

Each `GC` owns a single-threaded, non-moving heap. Use `create(T)` for a zeroed object, `box(value)` to copy a value, or `alloc_slice(T, len)` for a contiguous array. Typed allocations skip scanning when `is_atomic(T)` proves that the type contains no pointers. Use `alloc_atomic` for raw buffers only when they cannot hold managed references.

The collector treats words in registers, the active stack, mutable globals and reachable non-atomic objects as potential pointers. An interior pointer keeps the entire allocation alive. A coincidental address can also keep an object alive. References stored only in an arena, a manual collection or another heap are invisible to this scan. Use `heap.pin(ptr)` while such a reference is needed and balance each pin with `heap.unpin(ptr)`. A finalizer must not allocate into or mutate its collecting heap.

Small objects up to 8 KiB share spans of equal-sized slots. Larger objects get dedicated spans. Collection pauses the calling thread, marks reachable slots and exchanges the allocation and mark bitmaps. The allocator finds free runs on demand and zeroes each allocation before returning it. Empty small spans can be reused for one cycle before being released. `heap.destroy()` releases all spans immediately.

`GC.new()` starts with a 1 MiB collection threshold. Use `GC.with_threshold(bytes)` to choose another minimum or `heap.set_threshold(bytes)` to adjust it later. The default next threshold is the greater of this minimum and twice the surviving payload bytes. `heap.stats().live_bytes` includes allocations since the last collection and excludes slot padding, reserved spans and allocator metadata. Lower thresholds can reduce memory consumption at the cost of more frequent scans. Call `heap.collect()` to collect explicitly, including while automatic collection is disabled.

### Dynamic heaps with native roots

```abyss
gc := cmpt GC.new()

main :: fn() {
    test := gc.box(100)
}
```

The argument determines the boxed type. This example fits below the default threshold. If the span registry cannot grow, the allocator frees the unpublished span and returns failure to the heap's retry path. On the slow path a failed allocation outside a running collection gets one retry. If the threshold already triggered a collection attempt, the retry skips a second scan. If the heap has no spans, there is nothing to reclaim before retrying. This can change the number of collections and when idle spans are released under pressure. Check for a null result before dereferencing.

`heap.try_capture_roots()` returns false on failure to grow the root buffer. `heap.capture_roots()` traps on failure. During `collect()` an incomplete capture aborts before marking. If the traversal worklist runs out of space, the heap discards partial marks and restores the previous live counts before returning. Both cases return zero reclaimed objects and skip finalization and sweep. A zero return alone cannot distinguish a skipped cycle from one in which everything survived.

The [symbolic package check](09-seal.md#native-conservative-collection) covers linked paths through capture, tracing and sweep for a populated heap in [Reef](../../pods/seal/examples/reef/main.a). The proof applies to the specific linked image and heap shapes it reaches.

### Dynamic heaps with explicit roots

`GC.with_roots(threshold, words)` borrows a stable `Slice(u64)` as the entire root set for manual and threshold-triggered collection. Keep its storage alive at a fixed address until `destroy`. Publish every live reference before an allocation that might collect. Update the slot when a list grows or a buffer moves. An interior address keeps its containing object alive. Dropping the last root allows reclamation even when a local variable still holds the old pointer.

```abyss
roots := .[0 as u64]
h := GC.with_roots(4096, as_slice(&roots))
defer h.destroy()
p := h.create(u64)
roots[0] = p as u64
*p = 42
h.collect()
if *p != 42 { trap() }
```

`h.collect_from(words)` supplies roots for one cycle. It leaves the heap's normal collection policy unchanged. With either API the same heap still traces pinned objects and protects an object being resized. This mode bypasses ambient register, stack and global capture. Use `GC.new()` for ordinary conservative discovery.

Small heaps look up addresses by span range and switch to page indexing above eight spans. The [Canopy example](../../pods/seal/examples/canopy/main.a) combines automatic and manual collection with a growing managed list. It keeps a pair of linked nodes live with `pin` while clearing the list, then releases the pair with `unpin` before the final sweep.

### Fixed storage with explicit roots

Use `std.gc.FixedHeap(T, N)` for a stationary, single-span pool with a bounded worklist. Each object occupies a positive multiple of eight bytes up to 8192 bytes and all `N` objects together fit in 32 KiB. Metadata and the worklist require additional space. The pool reuses the collector's slot allocation, interior lookup, marking and bitmap rotation.

```abyss
std :: import("std")
Node :: struct { next &Node, value u64 }

main :: fn() {
    pool: std.gc.FixedHeap(Node, 8)
    pool.init()
    root := pool.create()
    root.next = pool.create()
    roots := .[ root ]
    if pool.collect(as_slice(&roots)) != 0 { trap() }
}
```

Call `init` once at the final address. The pool stores pointers into itself. Keep it in place and pass it by reference. `create` returns a zeroed slot or null when full. Initialize all fields required by the type before using the payload. `collect` returns the number of freed objects. Include every live external reference in the root slice and use aligned word fields for references. The collector accepts interior addresses, follows candidate pointers conservatively and skips atomic payloads. Pointers to reclaimed objects stay invalid even if a later call reuses the address.

This pool has no runtime root scan, finalizers, cross-pool tracing or automatic growth. The dynamic `Heap` remains the general allocator. The [reachability tests](../../pods/seal/tests/test_reachability.a) check a graph lemma in isolation. They do not establish that a collector discovered every live root.

## 5. Ownership Discipline

Use an arena by default when allocations share a lifetime. Keep ownership explicit for every allocation strategy.

- Every `Arena.new` and `OsAlloc`-backed `List`, `Map`, `Set`, and `String` has an owner, and the owner calls `destroy`.
- Slices are views; they are never freed.
- Free in reverse order of creation when lifetimes are nested.
- Prefer one arena per phase over many small allocations, then destroy it once.
- Keep heap allocations behind a struct that frees them in its own `destroy`.

```abyss
Arena :: import("std").alloc.Arena

Report :: struct {
    rows List(Str)

    destroy :: fn(self &Self) {
        self.rows.destroy()
    }
}

main :: fn() {
    arena := Arena.new(8192)
    report: Report = .{ rows: List(Str).new(&arena) }
    report.rows.push("first")
    report.rows.push("second")
    print(report.rows.len)
    report.destroy()
    arena.destroy()
}
```

---

[Previous: Filesystem & Paths](04-fs-and-path.md) | [Next: System & Threading →](06-sys-and-threading.md)
