# Collections

The collections in `std/collections` are flat, contiguous, and cache-friendly. Every collection stores a 16-byte dual-vtable `Allocator` (`std/alloc`) and requires an explicit allocator at construction time. `List`, `Map`, `Set`, and `String` are injected by `std/prelude` and need no import.

```abyss
main :: fn() {
    scores := List(i32).new(alloc.os_handle())
    scores.push(95)
    scores.push(100)
    print(scores.get(0))

    lookup := Map(i32, i32).new(alloc.os_handle())
    lookup.insert(7, 8080)
    print(*(lookup.get(7)))

    scores.destroy()
    lookup.destroy()
}
```

---

## 1. `List(T)`

`List(T)` is the single unified dynamic array in Abyss. It stores its `Allocator` handle (`alloc Allocator`, 16 bytes) alongside `ptr`, `len`, and `cap` (40 bytes total). Pointer-free element types automatically dispatch through the allocator's atomic vtable at compile time with zero runtime flag overhead.

`List(T).zeroed(&alloc, count)` constructs a list with `count` elements initialized to all-zero bytes. `v.grow_zeroed(count)` preserves existing elements and zeroes only the new suffix. Smaller counts leave the list unchanged. Use these operations only when an all-zero representation is valid for `T`.

```abyss
main :: fn() {
    numbers := List(i32).new(alloc.os_handle())
    numbers.push(10)
    numbers.push(20)
    numbers.set(1, 25)
    print(numbers.len)
    print(numbers.last())
    numbers.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(a &A: type) Self` | Initial capacity 4. |
| `empty` | `fn(a &A: type) Self` | No initial allocation. |
| `with_cap` | `fn(a &A: type, initial_cap u64) Self` | Pre-reserve (minimum 4). |
| `zeroed` | `fn(a &A: type, count u64) Self` | Pre-populated with `count` zeroed elements. |
| `from_alloc` / `empty_with` / `with_cap_with` | `fn(a Allocator, ...) Self` | Construct from a type-erased `Allocator`. |
| `try_reserve` | `fn(self &Self, additional u64) bool` | Reserve space for additional elements. Returns `false` on overflow or allocation failure. |
| `try_push` | `fn(self &Self, val T) bool` | Append one value or return `false` without changing the list. |
| `destroy` | `fn(self &Self)` | Free backing storage through `self.alloc`. |
| `push` | `fn(self &Self, val T)` | Append. |
| `pop` | `fn(self &Self) T` | Remove and return the last element (scrubs non-atomic slots when required). |
| `get` | `fn(self &Self, idx u64) T` | Read by index. |
| `set` | `fn(self &Self, idx u64, val T)` | Write by index. |
| `last` | `fn(self &Self) T` | The final element. |
| `is_empty` | `fn(self &Self) bool` | Length is zero. |
| `contains` | `fn(self &Self, val T) bool` | Linear membership. |
| `dedup` | `fn(self &Self)` | Remove repeated neighbors in place. |
| `extend` | `fn(self &Self, src &T, count u64)` | Bulk-append `count` elements from `src`. |
| `clear` | `fn(self &Self)` | Set length to zero, keep capacity. |
| `mark` / `reset` | `fn(self &Self) u64` / `fn(self &Self, mark u64)` | Save and restore length for scoped growth. |
| `reserve` | `fn(self &Self, additional u64)` | Ensure room for `additional` more. |
| `swap_remove` | `fn(self &Self, idx u64) T` | Remove `idx` by swapping in the last element. |
| `ptr_at` | `fn(self &Self, offset u64) &T` | Pointer to an element. |
| `as_slice` | `fn(self &Self) Slice(T)` | Borrow as a slice. |
| `iter` / `iter_ref` | `fn(self &Self) Iterator(T)` / `RefIterator(T)` | Value and pointer iteration. |
| `collect` | `fn(a &A: type, iter Iterator(T)) Self` | Drain an iterator into a new list. |

Fields are `alloc Allocator`, `ptr &T`, `len u64`, `cap u64`. Iterate values with `for item in v`, or pointers with `for ref in &v`.

```abyss
gc := cmpt GC.new()

main :: fn() {
    items := List(i32).empty(&gc)
    if not items.try_push(21) { ret }
    _ := gc.collect()
    if items.last() != 21 { trap() }
}
```

## 2. `Map(K, V)`

`Map(K, V)` is an open-addressing, linear-probing table carrying its `Allocator` handle (56 bytes total) with parallel key, value, and occupancy arrays. Keys are hashed via `std/hash.hash_bytes` over `info(K).size` raw bytes and compared with `std/hash.bytes_equal`. When `info(V).size == 0` (for example `unit`), `Map` skips allocating, freeing, zeroing, reading, and writing the `values` array at compile time.

```abyss
main :: fn() {
    ages := Map(i32, u32).new(alloc.os_handle())
    ages.insert(1, 36)
    ages.insert(2, 41)

    if ages.contains_key(1) {
        print(*(ages.get(1)))
    }

    ages.remove(2)
    print(ages.len)
    ages.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(alloc &A: type) Self` | Capacity 16. |
| `empty` | `fn(alloc &A: type) Self` | No initial allocation. |
| `with_cap` | `fn(alloc &A: type, initial_cap u64) Self` | Minimum 16. |
| `from_alloc` / `empty_with` / `with_cap_with` | `fn(alloc Allocator, ...) Self` | Construct from a type-erased `Allocator`. |
| `destroy` | `fn(self &Self)` | Free backing arrays through `self.alloc`. |
| `insert` | `fn(self &Self, key K, val V) bool` | `true` if the key was new, `false` if it updated. |
| `get` | `fn(self &Self, key K) &V` | Pointer to the value, or a null pointer if absent. |
| `contains_key` | `fn(self &Self, key K) bool` | Membership. |
| `remove` | `fn(self &Self, key K) bool` | `true` if the key was present (scrubs non-atomic slots when required). |
| `is_empty` | `fn(self &Self) bool` | No entries. |
| `clear` | `fn(self &Self)` | Drop all entries, keep capacity. |

`get` returns `&V` so you can read or mutate the stored value in place; a missing key yields `0 as &V`. Check with `contains_key`, or compare the pointer against `0 as &V` before dereferencing. Fields are `alloc`, `keys`, `values`, `occupied`, `len`, and `cap`.

```abyss
Interner :: import("std").interner.Interner

main :: fn() {
    names := Interner.new()
    ports := Map(u32, i32).new(alloc.os_handle())
    ports.insert(names.intern("http"), 80)
    ports.insert(names.intern("https"), 443)
    print(*(ports.get(names.intern("https"))))
    ports.destroy()
    names.destroy()
}
```

## 3. `Set(T)`

`Set(T)` is a thin wrapper over `Map(T, unit)`. Because `unit` is zero-sized, `Map` allocates no `values` buffer.

```abyss
main :: fn() {
    seen := Set(i32).new(alloc.os_handle())
    print(seen.insert(42))
    print(seen.insert(42))
    print(seen.contains(42))
    seen.remove(42)
    print(seen.len())
    seen.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` / `empty` / `with_cap` | `fn(alloc &A: type, ...) Self` | Capacity 16 minimum. |
| `from_alloc` / `empty_with` / `with_cap_with` | `fn(alloc Allocator, ...) Self` | Construct from a type-erased `Allocator`. |
| `insert` | `fn(self &Self, val T) bool` | `true` if newly added. |
| `contains` | `fn(self &Self, val T) bool` | Membership. |
| `remove` | `fn(self &Self, val T) bool` | `true` if present. |
| `len` | `fn(self &Self) u64` | Number of elements. |
| `is_empty` / `clear` | — | Length checks and reset. |
| `destroy` | `fn(self &Self)` | Free backing storage. |

## 4. `Interner`

`Interner` maps a `Str` to a stable `u32` id: identical strings intern to the same id, and ids index back to their strings in insertion order.

```abyss
Interner :: import("std").interner.Interner

main :: fn() {
    table := Interner.new()
    a := table.intern("identifier")
    b := table.intern("identifier")
    print(a == b)
    print(table.get(a))
    print(table.len())
    table.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` / `with_cap` | `fn() Self` / `fn(initial_cap u64) Self` | Minimum 64 buckets. |
| `intern` | `fn(self &Self, s Str) u32` | Deduplicating insert; returns the id. |
| `get` | `fn(self &Self, id u32) Str` | The string for an id. |
| `len` | `fn(self &Self) u64` | Number of distinct strings. |
| `destroy` | `fn(self &Self)` | Free the table and its strings. |

## 5. `sort` and `hash`

`std/sort` provides an in-place heapsort over a slice:

```abyss
sort :: import("std").sort.sort

main :: fn() {
    values := List(i32).new(alloc.os_handle())
    values.push(3)
    values.push(1)
    values.push(2)
    sort(values.as_slice())
    print(values.get(0))
    values.destroy()
}
```

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `sort` | `fn(T type, values Slice(T))` | Sorts using `<` on the elements. |

`std/hash` exposes the hashing and byte-comparison primitives used by `Map` and `Set`:

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `hash_combine` | `fn(seed u32, value u32) u32` | Fold one 32-bit value into a seed. |
| `hash_words` | `fn(values Slice(u32), seed u32) u32` | Fold a slice of words. |
| `hash_bytes` | `fn(T type, val &T) u64` | Fast integer mixing (4/8 B) or 64-bit FNV-1a. |
| `bytes_equal` | `fn(T type, a &T, b &T) bool` | Byte-wise equality over `info(T).size`. |

## 6. Ownership and Cleanup

Every collection carries its allocator and owns its storage. Free it with `.destroy()` when its lifetime ends unless backed by an `Arena` or `GC`:

```abyss
process :: fn() {
    scratch := List(Str).new(alloc.os_handle())
    scratch.push("a")
    scratch.push("b")
    scratch.destroy()
}
```

Slices (`Slice(T)`, `[]T`) are views: they never allocate and never need cleanup.

---

[Previous: Core Primitives](01-core.md) | [Next: I/O & Formatting →](03-io-and-fmt.md)
