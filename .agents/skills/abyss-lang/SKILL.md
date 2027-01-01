---
name: abyss-lang
description: >-
  Authoritative language specification, idiomatic coding patterns, grammar reference,
  and standard library conventions for the Abyss programming language (.a files).
  Activate this skill whenever reading, writing, refactoring, formatting, testing,
  or debugging Abyss code, compiler sources, stdlib, tools, or runtime.
---

# Abyss Programming Language Guide

Abyss is a statically typed, expression-oriented systems programming language featuring orthogonal struct namespaces, compile-time reflection, arena memory management, and zero-cost abstractions. Abyss lowers to Keel AIR for direct interpretation, C99 emission, and native object emission. Compiler and standard-library runtime implementations are written in Abyss.

---

## 1. Golden Rules of Idiomatic Abyss

1. **Always use `Str` for text and paths:**
   - Prefer `Str` (`.{ ptr: &u8, len: u64 }`) for function parameters, return values, file paths, and string handling.
   - String literals `"..."` produce `Str`.
   - Only use `c"..."` (`&u8`) at the lowest boundary interfacing with external C runtime functions (`fopen`, `printf`).
   - Convert `&u8` to `Str` with `Str.of(cstr)`. Convert `Str` to null-terminated C string with `to_cstr(&arena, str)`.

2. **Import modules as namespace values:**
   - The prelude binds `compiler` and aliases such as `import`, `info` and `source_location`. Use normal calls and constant aliases. The at-sign prefix is invalid. The lexical call node supplies the file and span even through a re-export. An ordinary wrapper uses the call in its own body.
   - Write `std :: import("std")` for a namespace or `Arena :: import("std").alloc.Arena` to bind a member.
   - Sealed roots (`core`, `std`, and every `--map prefix=path` entry) are **default-private**: outside a root, only bare `import("core")`, `import("std")`, or `import("prefix")` is allowed — sub-path imports like `import("std/alloc")`, `../`, or symlink traversals into another root are hard compile errors. The compiler stays blind to `pod.json` and Sonar.
   - In imported modules, top-level `name :: import("...")` bindings are lazy and only loaded/parsed when referenced.
   - Public functions/methods cannot leak private nominal/enum types of the same root (checked recursively across pointers, arrays, tuples, unions, function types, and generic arguments). Struct fields whose type recursively contains a private type of the same root are automatically private outside the root (blocking member access, `T[name]`, literal construction, and destructuring, and omitted from external `info`).
   - Paths are compile-time `Str` expressions. Use `./` or `../` relative to the current file and slash-separated workspace paths for other imports.
   - Resolution tries `name.a` first and then `name/name.a`. Pass an explicit `.a` path to select a file directly.
   - Imports work in any expression. Module values are nominal structs with static members, so `typeof(import("path"))` is usable as a parameter or return type.
   - The compiler caches modules by canonical resolved path (resolving symlinks and `..`). Aliases share state, and module cycles are valid when their declarations can be resolved independently.
   - `abyssls` owns the in-memory source and token caches and retains frontend snapshots for open documents. Source overlays and file watcher events invalidate affected snapshots. The compiler frontend accepts a source loader and a tokenizer so tools can supply their own inputs.

3. **No Semicolons for Top-Level & Match Arms:**
   - Declarations and statements are separated by newlines or commas.
   - Semicolons at top level or in match arms cause syntax errors.

4. **Structs as Namespaces:**
   - A named struct or enum can declare associated constants, types, and functions with `::`. Access them through the type; they do not contribute to instance layout.
   - Enum backing types must be integer types, and discriminants must be compile-time integer constants (literals, constant bindings, or constant expressions). Both explicit and auto-incremented discriminants, as well as compile-time-known untyped integers bound to fixed-width integer types, are range-checked at compile time and rejected on overflow; use an explicit `as` cast for deliberate narrowing.
   - A struct's fields and associated bindings share one namespace. Reusing a name in the same struct is a compile error.
   - A function whose first parameter is `self` can also be called as `stream.close()` with an implicit receiver. The same function is available as `Stream.close` with its full signature. A function pointer stored in a field receives only the written arguments.

5. **Memory & Allocations:**
   - **Unified containers with explicit `Allocator`**: `List(T)`, `Map(K, V)`, `Set(T)` (built on `Map(T, unit)` with zero `values` allocation), `String` (wrapping `List(u8)` with `len()`, `cap()`, `ptr()`, `alloc()`, `is_empty()`, `clear()`, `set_len()`), and `Fmt` (wrapping `String`) all store a 16-byte dual-vtable `Allocator :: Dyn((AllocatorOps, AllocatorOps))` (`std/alloc`), where `.0` serves general (pointer-scannable) allocations and `.1` serves atomic (pointer-free) allocations chosen at compile time via `info(T).is_atomic()`.
   - Every collection constructor takes an explicit allocator: `List(T).new(&arena)`, `empty(&gc)`, `with_cap(alloc.os_handle(), n)`, `zeroed(&arena, n)`, `collect(&arena, iter)`, or `from_alloc(a)` / `empty_with(a)` / `with_cap_with(a, n)`. `Arena`, `OsAlloc`, `FixedBufferAlloc(N)`, and `GC` (`std/alloc/gc.Heap`) live under `std/alloc`; `Arena.new(size)` defaults to `OsAlloc` (and `Arena.new_in(&backing, size)` accepts any backing allocator). Custom allocators provide `alloc(self &Self, size u64) &u8` and optional `realloc`, `alloc_atomic`, `realloc_atomic`, `free`, `retire`.
   - Nested collections keep the allocator in each value. For example, use `List(List(i32)).empty(&gc)` and `List(i32).new(&gc)`. Creating a second generic record during inference preserves the pending method signature. Typed allocation, resize and scrub select the atomic or general path from `is_atomic(T)` at compile time. Keep the allocator receiver alive while its handles are in use.
   - Call `.destroy()` on manual/heap objects (`Arena`, `OsAlloc`-backed containers, `gc.Heap`) when their lifecycle ends, or schedule cleanup right after creation with block-scoped `defer expr` (LIFO on normal exit, `ret`, `break`, and `cont`). `defer` has type `unit`, cannot appear at file scope, and forbids `ret`/`break`/`cont` exiting its body.

6. **Leverage `core` and `std` Prelude Primitives:**
   - **Zero-Import Preludes**: The compiler automatically injects `core/prelude` and `std/prelude` into source files. The following symbols are **available without calling `import`**:
     - From `core/prelude`: `Maybe`, `Err`, `err`, `or_step`, `NonNull`, `NonZero`, `Str`, `CharIter`, `Iterator`, `RefIterator`, `range`, `Range`, `count`, `count_as`, `Slice`, `SourceLocation`, `TypeInfo`, `FieldInfo`, `TypeKind`, `null`.
     - From `std/prelude`: `alloc`, `Allocator`, `AllocatorOps`, `Arena`, `FixedBufferAlloc`, `GC`, `OsAlloc`, `List`, `Map`, `Set`, `String`, `fall`, `print`, `printf`.
   - Scalar types are ordinary core prelude bindings: `bool`, `type`, `unit`, `i8` through `i128`, `u8` through `u128`, `f32`, and `f64`. Use the short names for fixed types. For a computed compile-time width, use `compiler.int(bits)`, `compiler.uint(bits)`, or `compiler.float(bits)`; they return those same canonical types.
   - **`print` vs `write` Output Semantics**:
     - `print(value)` in `std.io` **automatically outputs a trailing newline (`\n`)** after the formatted value! It behaves like `println` in other languages. Never append `\n` to `print` or wrap it with an extra newline printer, or you will create double blank lines.
     - `write(value)` in `std.io` formats and prints `value` **without** a trailing newline. Use `write` for inline output, concatenations, or progress indicators.
     - `printf(pattern, args)` in `std.io` formats according to `pattern` without an automatic trailing newline.
   - **Display and debug**: `print`, `write`, `{}`, `String.of` and `Fmt.value` select `display :: fn(self &Self, F type, f &F)` on structs and enums at compile time. Use `f.str(s)`, `f.char(c)`, `f.text(s)` (quoted when nested), `f.value(item)` or `f.write(pattern, args)` to append to the borrowed output. Leave the trailing newline to the caller. Lists, slices, maps and sets show their contents. Without a display method, formatting falls back to reflection. Use `{:?}` to bypass display recursively and inspect fields and pointer addresses, including `&u8`.
   - **Read and parse with `std/io`**: Keep one `io.stdin()` reader per stream. Use `read_line(&arena)`, `read_token(&arena)`, `read(T, &arena)`, or `read_bytes(slice)`. Reuse a `String` with `read_line_into(&buffer)`, `read_token_into(&buffer)`, and `read_into(T, &buffer)`; returned text borrows the buffer until the next read into it. Use `io.parse(T, text)` for existing text. Operations return `T | io.InputError`; check with `is` or `match` before casting with `as`. `io.InputError.end_of_input` is distinct from `read_failed` and parse errors. Hosted targets also support decimal floats.
   - **Build text with `std/fmt`**: Use `fmt(&alloc, pattern, args)` for a new `String` and `fmt_into(&buffer, pattern, args)` to append to an existing one. Both specialize the template at compile time. Pass arguments as tuples: `.(name, value)`, or `.()` for an empty argument list. For single fragments, call `String` methods directly; use `Fmt` to chain small writes into a new fragment.
   - **Run native threads with `std/thread`**: Pass pointer-free captures by value with `spawn_with`. Use `spawn_shared` for explicit borrows, `Mutex(T)` to synchronize mutable state, and `join()` to collect a typed result.
   - **Measure elapsed time with `std/time`**: Capture `Instant.now()` and call `.elapsed().as_nanos()` or `.as_millis()`. Use `Instant.try_now()` if the host may lack a monotonic clock.
   - **Check terminal color with `std/sys/terminal`**: Call `supports_color(fd)` with the output descriptor (1 for stdout, 2 for stderr). It respects `NO_COLOR` and `TERM=dumb`.
   - **Inspect conservative GC roots and use `std/alloc/gc`**: Call `root_count()`, `read_roots(buf Slice(u64))`, or `collect_roots(&arena)` to scan candidate `u64` words from live registers, active stack frames, and mutable globals across VM, C99, ELF, and JIT targets. Use `GC` from `std/prelude` (alias for `std/alloc/gc.Heap`) with `gc.string()`, `gc.string_from()`, `gc.list(T)`, `gc.list_with_cap(T, cap)`, `gc.map(K, V)`, `gc.map_with_cap(K, V, cap)`, `gc.set(T)`, and `gc.set_with_cap(T, cap)` for conservative mark-sweep managed buffers (`is_atomic(T)` selects `alloc_atomic`/`realloc_atomic` automatically, and `retire` clears stale payload slots). Limits: each `gc.Heap` is single-threaded, finalizers must not allocate into or mutate the collecting `Heap`, and `cmpt` `is_atomic`/allocator/`gc.Heap` evaluations cannot return raw pointers into runtime values.
   - For [explicit roots on a dynamic heap](../../../docs/04-reference/05-allocators-and-mem.md#dynamic-heaps-with-explicit-roots), `GC.with_roots(threshold, as_slice(&roots))` borrows live storage at a stable address. Keep every live base or interior address published before an allocation can collect. Refresh the root after a buffer moves. Pair each successful `pin` with `unpin` on the same live object. Initialize optional fields with `.none()` because zeroed bytes can encode a present value. `collect_from(slice)` sets the roots of one cycle. Default `GC.new()` still captures conservative roots.
   - For a bounded, single-span pool use `std.gc.FixedHeap(T,N)` at a stable address. Initialize once with `init()`. Handle `create()` returning null. Pass a complete `Slice(&T)` of explicit roots to `collect` and discard reclaimed pointers. Use word-aligned references and zero-initializable slot types with sizes divisible by eight, at most 8 KiB per slot and 32 KiB of payload total. Never move or copy an initialized pool. See [Grove](../../../pods/seal/examples/grove/main.a).
   - For an ordinary global heap use `gc := cmpt GC.new()`. A call such as `gc.box(100)` infers the captured type. Check for null before dereferencing. Keep native root policy unchanged. `try_capture_roots()` can report buffer allocation failure. On an incomplete native capture or trace, `collect()` preserves live objects and returns zero. Check membership explicitly when it is a functional requirement. See [nested GC lists](../../../pods/seal/examples/reef/main.a) and [the verified scope](../../../docs/04-reference/09-seal.md#native-conservative-collection).
   - Use `List(T).empty(&alloc)` with `try_reserve(additional)` or `try_push(value)` for fallible growth. Failure returns false and keeps the original contents and capacity. The ordinary `reserve` and `push` interfaces still trap on failure.
   - **Heap internals**: Keep collection in `std/alloc/gc` with the existing backend root reader. `GC.new()` starts at 1 MiB. A failed slow allocation outside a collection gets one retry. A threshold-triggered attempt and the retry share at most one collection scan. `GC.with_threshold(bytes)` selects a different minimum. Objects up to 8 KiB share size-class spans with allocation and mark bitmaps. The span cursor covers the allocated prefix, and the previous marks identify survivors beyond it. Keep exact allocation extents for interior pointers, even when the scan size shrinks. Pin references held only in unmanaged storage or another heap, then balance each pin with `unpin`.
   - **Parse command lines with the `cli` pod**: Declare typed options with `cli.flag`, `cli.value`, `cli.optional`, `cli.repeated`, and `cli.arg`. Use the same schema with `cli.Parser(Settings).parse`, `.terminal_help` for stdout, and `.help` for plain text. Keep target checks and other application policy in the caller; see `docs/04-reference/08-pods-and-testing.md`.
   - **Prefer High-Level Abstractions**: Never write low-level C-style null checks, ad-hoc arrays, or manual loop copies when standard collections (`List`, `Map`, `Set`) or abstractions (`Maybe`) can make the code clean, concise, and expressive.
   - **Embrace `Maybe`, `T | E` Error Unions, and `or` Unwrapping**: Use `Maybe` for optional values (`is_some`, `is_none`, `unwrap`, `unwrap_ref`, `unwrap_or`) instead of sentinels. For typed errors, return `T | Error` (or `T | Err(T)` with `err(value)` when success and error share the same type). Use `or` for concise unwrapping without new keywords or `or e { ... }`: it works on `Maybe(T)`, tagged unions (target inferred from annotation, return, call arg, unique fallback literal, `rhs as T`, or `lhs as T`), and custom wrappers providing `as_union()` (unwrapped recursively via `core.or_step`) or `is_some()`/`unwrap()`. Braces are optional on `or`, and `ret`/`break`/`cont` work directly; use `match` when you need the error payload. On `bool`, `or` remains logical OR; on `Maybe(bool)`, it unwraps (`some(false) or true` == `false`). All tagged unions automatically use compact tags (`u8`/`u16`/`u32`), `tag_only` all-ZST layout, and recursive niche optimization (`bool`, sparse `enum`, inner union, struct/tuple, array element 0, and single-field wrappers declaring `__niche__ :: .(start, count)` — e.g., `NonNull`, `NonZero`, `Maybe(Maybe(bool))` == 1 B; nullable `&T` stays tagged).
   - **Use `null()` at raw pointer boundaries**: The result pattern `&T: type` captures its pointee type from context, as in `ptr: &u8 = null()` or `ptr == null()`. Give the result a pointer type if there is no other context. `null` is an ordinary prelude binding.
   - **Boolean Constants & Structural `match` Equality**: `true` and `false` are ordinary `core/prelude` constants (`1 == 1` and `1 != 1`), not keywords (Abyss has 19 keywords total). When `match` compares structs, nominals, tuples, arrays, or `Str`, it lowers through `core.eq(&a, &b)`, which calls `a.eq(*b)` when `T` defines `eq` and otherwise compares unions, arrays, and fields structurally at compile time; scalars, enums, `bool`, and union tags keep direct `Op.eq`.
   - **Index raw pointers directly**: Use `ptr[i]` to read or write and `&ptr[i]` to take an element address. The integer offset is in elements and may be negative; the caller must keep the access inside valid storage.

7. **Iterators, `for` Loops, and DOP Design:**
   - Prefer custom iterators combined with `for item in collection` loops over manual index-based `while` loops wherever applicable.
   - Write integer literals directly through `0xffff_ffff_ffff_ffff`. Larger magnitudes fail during parsing. Context supplies the type. Unconstrained magnitudes default to the first fitting type among `i32`, `i64` and `u64`.
   - Use `for i in n` (or `for _ in x`) on any integer expression `n` to iterate half-open from `0` up to `n - 1` in `n`'s integer type (defaulting small literal counts to `i32`, yielding 0 iterations when `n <= 0`), and `range(first, end)` for explicit bounds. Use `for index, value in count(), items` for zero-based `u64` indices, or `count_as(T)` for another integer type. Counters wrap and keep yielding; a finite partner or `break` ends the loop.
   - Use `for .(key, value) in entries`, `for Row.{ name } in rows` or `for .[first, _] in pairs`. Nested patterns and `_` discards are valid. Each top-level pattern consumes one source.
   - `for` adapts sources through the prelude's `iter` or `iter_ref`. Use `for value in array` for values, `for ptr in &array` for element pointers, and `for i in n` (or `iter(&n)`) for integer counts `0..n-1`. For explicit adapters use `iter(&value)`, `iter_ref(&value)`, or `as_slice(&value)`; these borrow arrays or delegate to a nominal type's method. Use `array_len(array)` for its fixed length. Borrowed views must not outlive their storage.
   - `has_method(T, "name")` queries instance methods at compile time, and `compiler.member(T, "name")` resolves associated constants or methods via the same dot-lookup and visibility rules. `compiler.static_ref(value)` returns `&T` to a static global initialized once before `main()` per specialization/call site. `compiler.struct_type(fields[, Template])` builds real structs from a compile-time `[N]` or `Slice` of `StructField` (`{ name Str, type_id u32 }`) or generates real forwarding methods from `compiler.Forward(M)` (`{ name Str, receiver Str, target [M]Str }`) onto an optional nominal template, rejecting duplicates and invalid `type_id`s. `core/dyn.a` builds `Dyn(Iface)`, `dyn(Iface, &val)`, and `vtable_of(Iface, T)` on top of these primitives with no compiler `vtable` special cases, no arity limit, contextual `.of(&val)`, flat tuple composition `(Writer, Reader)`, and zero-cost `.view(Target)` narrowing (ambiguous colliding names are hidden on the outer `Dyn` and disambiguated via `.view`). `info(T).length` returns the fixed length or zero for other types. A helper with generic or `cmpt` parameters can use `_` for a return type inferred from the specialized tail expression. Prefer an explicit result for recursion.
   - Embrace Data-Oriented Programming (DOP) principles: keep data structures contiguous and flat, separate data from transformation, and prioritize speed, beauty, and conciseness.

8. **Comments, Characters, and Single-Line Sequencing:**
   - **Comments:** Single-line only, written with `--` (e.g. `-- note`). Double-slash `//` is NOT valid Abyss syntax.
   - **No `char` Type:** Abyss does not have a `char` primitive. Character literals like `'a'` are compile-time `untyped int` and coerce to any integer or float.
   - **Comma Expression Sequencing:** Because Abyss has no semicolons, multiple expressions or statements on the same line are separated by commas `,`:
     ```abyss
     val := { a := 2, a + 3 }
     print(1), print(2)
     ```

9. **Automatic Dereference (Auto-Deref):**
   - **Never write clumsy manual dereferences like `(*a).b`, `(*ptr).field`, `&(*eng).nexus`, or `(tbl).lhs(id)`!**
   - Abyss has seamless automatic dereferencing for all member and field accesses: write `a.b.c.d` and `tbl.lhs(id)` directly.
   - Pointers to fields/subsystems take the address directly without dereferencing: write `db := &eng.nexus` and `tbl := &db.hir`. The compiler automatically dereferences pointers as deeply as necessary without extra parentheses or asterisks.

10. **Newlines as Separators:**
    - A newline can replace the comma between statements or list items. Examples:
      - Array literals:
        ```abyss
        items := .[
            1
            2
            3
        ]
        ```
      - Struct literals: `.{ x: 10 \n y: 20 }`
      - Function arguments / parameters: `foo(a \n b)`
     - Keep commas within grouped names such as `a, b i32` and within multiple match patterns on the same line.
    - Keep trailing comments on the line they describe and retain a blank line between related groups of statements or fields. Keep short literals compact and put one entry per line when a list needs to wrap.

11. **Deferred Type Inference & Lean Annotations:**
    - Rely on the bidirectional unification engine: omit redundant type annotations inside function bodies.
    - Every declared parameter requires an argument: use `List(i32).new(&arena)` and call `fn(T type, a, b T) T` as `add(i32, 1, 2)`. In `fn(a, b T: type) T`, the type pattern captures `T` without adding a parameter. A fixed array pattern `[N: u64]T: type` captures a length and element type; `Buffer(T: type, N: u64)` captures a nominal type's specialization arguments. Captures are compile-time bindings. A result pattern such as `&T: type` can capture its type from context.
    - Explicit type annotations are strictly reserved for boundary points: function parameters and explicit function return types.

12. **Typed metaprogramming**
    - `cmpt` evaluates expressions during compilation. Simple values fold from HIR and more complex expressions run through Keel on the host. Strings always remain data. The old `#` syntax is invalid.
    - `for cmpt i in count` specializes a single body for each immutable `u64` index from zero up to the exclusive compile-time integer count. A zero count skips type checking the body. Prefer ordinary `for` for uniform work and large inputs. There is no separate `else`, `cont` or `break` target. The current caps are 65,536 iterations and a shared expansion budget of 1,048,576 typed nodes.
    - For a struct or tuple use `for cmpt .(name, ty) in T`. Both bindings are constants, respectively a `Str` and a `type`. Use `_` to discard one. Only visible fields appear, in declaration order. The empty case skips the body.
    - Use a constant `Str` in brackets for typed field access. Use the same constant name with `T[name]` to select its type. A runtime key is invalid. The same visibility and mutation rules apply as for a named field.
      ```abyss
      show :: fn(x T: type) {
          for cmpt .(name, ty) in T {
              item: ty = x[name]
              print(item)
          }
      }
      ```
    - `info(expr).type` is the reflected type. `info(T).type` gives T itself and `typeof(T)` gives the metatype. Reflection does not evaluate the argument. Use `info(T).size`, `.name`, `.length` and `.kind` for direct projections. Use `compiler.element_type(T)` for pointers and arrays. A runtime descriptor supports `.field(name)`, `.iter()`, `.is_integer()`, `.is_numeric()` and `.is_atomic()`. A runtime descriptor has no `.type` member.
    - Treat `info(T)` metadata as read-only. Requests in one file can share the same graph. Compare type IDs within one compilation and avoid persisting them across builds.
    - `List(T).zeroed(&alloc, n)` and `v.grow_zeroed(n)` initialize storage with zero bytes. Only use them for types that permit that representation. `std.convert.decimal_value` expects a validated decimal token. Use `std.io.parse` when reading user input.
    - `fall(source_location())` reports the current file, one-based line and byte column and exits with status 1. Forward a `SourceLocation` explicitly to preserve the caller's location. Use `compile_error("message")` for a reachable compile-time failure.
    - `std.fs.Embed.file` reads raw bytes. Evaluate `Embed.tree` or `Embed.sources` with `cmpt` and use `Embed.lookup(archive, name)` to retrieve packed files.

---

## 2. Quick Syntax Cheat Sheet

### Variables & Constants
```abyss
x := 42                 -- Mutable binding with inferred type
count: u64 = 100        -- Explicit type annotation
PI :: 3.14159           -- Constant binding (evaluated at comptime)
```

Use `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, and `>>=` to update a writable target with the corresponding binary operator. Compound assignment evaluates the target once, reads its old value before evaluating the right-hand side, and returns the stored value. For example, `items[next_index()] += delta` calls `next_index()` once.

### Contextual Dots

Use `p := Person.{ name: "John" }` or `p: Person = .{ name: "John" }`. The same rule covers `Pair.(.hot, .empty())`, `[2]Mode.[.cold, .hot]` and specialized types such as `Box(Mode).{ item: .hot }`. An array literal attaches to the complete type, so `[2]&Mode.[&a, &b]` and `([2]&Mode).[&a, &b]` are equivalent. Dot member/literal syntax does not depend on horizontal spacing; newline boundaries are still respected.

`s: Str = .empty()` resolves to `Str.empty()` at compile time. An annotation, assignment, parameter, return, field, element or comparison can supply the expected type. In a generic call supply enough information to determine the receiver. Qualify an ambiguous member or a member without context. Use `mode := Mode.hot` when inferring the variable's type. Both `.hot == mode` and `mode == .hot` work. A free `.test()` never falls back to a global function.

### Tuples

Use `(i32, Str)` for a structural type, `Pair :: struct(i32, Str)` for a nominal declaration, and `.(12, "label")` for a literal. Nominal types retain binding identity. A literal can initialize a nominal tuple in context.

```abyss
Pair :: struct(i32, Str)

main :: fn() {
    pair: Pair = .(12, "label")
    .(.(number, _), label) := .(pair, "outer")
    print(number)
    print(label)
}
```

Access positions with `.0` and `.1`. Use `(T,)` for a one-element structural type and `()` for an empty type. Nominal equivalents are `struct(T)` and `struct()`. Use `.(item)` and `.()` for values and patterns.

### Destructuring

- Always dot the pattern. Use `.(a, b) := pair`, `.{ name } := person` or `.[x, y] := array`. A prefix such as `Pair.(a, b)`, `Person.{ name }`, `Box(T).{ item }` or `[2]i32.[x, y]` checks the source type and gives context to the initializer. Arrays have structural length and element types.
- Use `:=` for fresh locals and `=` for existing writable places. In `.(a, b) = .(b, a)` or `.[xs[1], xs[0]] = xs`, destination addresses are captured left to right, then the source is evaluated once, then stores occur in pattern order. Always dot tuple literals, even when nested or on the right of a destructuring operation. Ordinary parentheses group one expression or form a tuple type.
- Match tuple arity and fixed array length exactly. Use `_` to discard positions. Select any subset of struct fields by name. Nest patterns as in `.{ point: .(x, y) }`. For renaming, write `label := person.name`. In a literal, `.{ name }` means `.{ name: name }`.
- Each name must be unique across a pattern or lockstep loop. In `match .(a, b) in value` each explicit arm checks its own payload and binds fresh locals. A composite binder introduces no names in `else`. A single-name binder keeps the whole value there.

### Functions & Methods
```abyss
-- Standalone function
add :: fn(a, b i32) i32 {
    a + b               -- Implicit tail return
}

-- Struct with constructors and methods
Point :: struct {
    x i32
    y i32

    new :: fn(x i32, y i32) Self {
        .{ x: x, y: y }
    }

    distance_sq :: fn(self &Self) i32 {
        self.x * self.x + self.y * self.y
    }
}
```

### Control Flow

`match` evaluates its subject once and selects the first matching arm. Write `.variant` or `Enum.variant` for enums. Bare variant names are invalid. Unions use member types and optionally bind the payload with `match x in value`. In a union fallback `x` keeps the union type. Cover every enum variant, union member or boolean value, or use a final `else`. For every other type, including numbers, strings and aggregates, `else` is mandatory. Patterns and arm results have independent contexts. Pattern arms require braces. The final `else` accepts a single expression or a braced block.

`if`, `while`, and `for` always require a braced `{ ... }` body to separate their header from the body without whitespace ambiguity. Their optional `else` branch (and `match`'s final `else`) accepts a single expression, an `else if`, or a braced block.

`while` and `for` discard their body values. Natural completion evaluates the optional `else` and yields its value, or yields unit if absent. `break value` exits the inner loop with that value and skips `else`; bare `break` yields unit. Result types must agree. A literal `while true` can yield a value without an `else`. The loop is no longer active in its `else` branch, and `for` variables are local to its body.

```abyss
-- If-else (can be an expression)
val := if cond { 10 } else { 20 }
label := if cond { "ready" } else "waiting"
answer := while true break 42

-- While loop
while i < len {
    if should_skip(i) { cont }
    if should_stop(i) { break }
    i += 1
}

-- For loop over iterators
for item in collection {
    process(item)
}

match status {
    .ok { handle_ok() }
    .error { handle_err() }
    else { fallback() }
}

match byte {
    'A', 'a' { handle_a() }
    else fallback()
}

match val in union_val {
    i32  { print_i32(val) }
    bool { print_bool(val) }
}

match union_val {
    i32, f32 { handle_numeric() }
    else     { fallback() }
}
```

### Memory Management, Collections & GC
```abyss
arena := Arena.new(65536)
buf := FixedBufferAlloc(256).new()
os_items := List(Str).new(alloc.os_handle())
os_items.push("hello")

arena_list := List(i32).new(&arena)
arena_list.push(10)

gc_heap := GC.new()
managed := gc_heap.list(i64)
managed.push(42)

s := String.new(&arena)
s.push_str("ok")

s_buf := String.new(&buf)
s_buf.push_str("stack")

-- Clean up
gc_heap.destroy()
os_items.destroy()
arena.destroy()
```

---

## 3. Development & Verification Workflows

`std/mem.mem_zero(ptr,n)` delegates to `mem_set`. `mem_eq(a,b,n)` returns a Boolean and stops at the first mismatch. Both take byte pointers and a `u64` count. Provide valid ranges for every accessed byte.

For `.seal` proofs, linked x86-64 function verification and Seal diagnostics, use [`$abyss-seal`](../abyss-seal/SKILL.md). Use a normal linked function. Resolve a duplicate with `from caller` after the contract signature or a path such as `from main/main/left`. A scoped library contract only applies automatically to its selected linked address. See [the span contracts](../../../docs/04-reference/09-seal.md#span-contracts). Link the final Linux executable without PIE and retain its symbol table. Use `byte` for a single `u8` or `pair u64 add64 = add(x, y)` for a two-argument `u64` sum. Pair contracts support matching input and output widths of 8, 16, 32 or 64 bits. Keep the [contracts and symbolic proof](../../../pods/seal/examples/words/) outside the Abyss source. Use `requires` and `ensures` for guarded properties and `read` for [one indexed byte read](../../../pods/seal/examples/reads/). Use `buffer` for [whole-buffer transformations](../../../pods/seal/examples/buffers/) with two indices and `when(predicate,store(...))` for guarded updates. Prefer [logical function cuts](../../../pods/seal/examples/portable/) such as `invariant i fill(d,value,n) variant sub(n,i)` for scalar indexed loops. Use a fresh logical index across linked builds. The legacy [loop contracts](../../../pods/seal/examples/loops/) still use machine counters. For SysV calls, stack frames, multiple objects and wide memory use [function manifests](../../../pods/seal/README.md#function-manifests). List callees first, check the exact final addresses and report trusted runtime assumptions. Check each prefix and decreasing `n - i` obligation. The `fn` lifter reconstructs a block graph with guarded SSA joins from x86-64 ELF bytes. Report the trusted machine translation, path and memory simplifications, VC generation and induction argument. A discharged residual circuit alone does not prove the translation. Use `import tactics` for shared proof functions, or `--module helpers.seal` and `import helpers` for explicit project libraries. Keep the caller’s region and lifetime assumptions explicit. Verify high bits with an independent reference.

For `Dyn` and allocator proofs inspect the [virtual call rules](../../../pods/seal/README.md#virtual-calls). Match `dispatches` by address and PC. Explicit `slot` contracts are preconditions for isolated functions. Ordinary hosted code needs no table annotations.

For automatic symbolic safety use `sonar seal prove --json` followed by `sonar seal check --json`. The default checks hosted `main` plus all local contracts. Require `mode=check`, `entry=main`, `ok`, `certificate_checked` and both `memory_safety` and `end_to_end`. The target is never invoked. See [Harbor](../../../pods/seal/examples/harbor/) and the [memory model](../../../docs/04-reference/09-seal.md#check-a-closed-executable). A memory claim covers modeled machine objects under the recorded assumptions. Retire the old profile field and flags and regenerate evidence.

For package proofs on Linux x86-64, use [Sonar Seal](../../../docs/04-reference/08-pods-and-testing.md#verifying-a-pod-with-seal). Put one named `fn` per `seal/specs/NAME.spec.seal` and optional scripts in `seal/proofs/`. `sonar seal prove --entry NAME --json` creates `seal/seal.lock` and a local aggregate certificate for the direct-call closure on the linked ELF. Require matching `sonar seal check --entry NAME --json`, `ok` and `replayed`. `status` reports freshness only. Keep the intended entry, contract and checker pinned. Dependencies supply their own specifications. Inlining can remove an edge. `alias(view,p)` requires the same region base and `readonly(p)` forbids write permission through aliases. Treat machine translation, wire bindings and closure discovery as trusted.

For a linked `fn` manifest, `./seal prove ELF SPEC -o CERT --json` records the derivation. Use `./seal check ELF SPEC CERT --json` with independently pinned inputs and checker. The certificate binds the full ELF, specification and model. Report trusted translation and runtime assumptions even after replay. See [certificate replay](../../../pods/seal/README.md#replaying-a-certificate) and [the packet examples](../../../pods/seal/examples/pktvault/) for `layout`, hexadecimal and infix expressions, `map` and `fold` cuts, wide frames and bounded stack borrowing. Recheck each optimized executable separately. A scalar rebuild cannot certify a vectorized binary.

For compiler work, use the [architecture reference](./references/architecture.md). Read instance-specific facts through `db.hir.facts(id)` and slot helpers on Nexus. Use `no_id` for missing raw indices, `.none` for typed IDs and constants such as `types.ty_bool` for primitive types. Use `types.children(ty)` for a read-only walk of structural children. Field names and nominal creator arguments have their own APIs.

The repository provides the `./abyss` driver script:

Command | Purpose
:--- | :---
`./abyss r <file.a>` | Run `.a` file directly on the AIR interpreter.
`./abyss b <file.a>` | Compile `.a` file to optimized native binary via C backend.
`abyssc b --verbose <file.a>` | Emit compact, color-free, high-signal diagnostics on stderr optimized for scripts and AI agents (also works with `r`).
`./abyss br <file.a>` | Build and immediately execute native binary.
`./abyss test [filter]` | Run compiler fixtures across C and the AIR interpreter, plus ELF and JIT on supported Linux hosts.
`./abyss bench [--elf] [source]` | Compare compile time, throughput, peak RSS, compiler source and executable sizes. Detailed samples use serial optimization. Timed samples use the normal optimizer. Hosted ELF builds report link time separately.
`./abyss bootstrap [n]` | Verify multi-generation bit-identical self-hosting fixed-point.
`./abyss promote [n]` | Verify and promote compiler binary to `./abyssc`.
`./abyss fmt [--width N] <path> ...` | Format files or directories in place. The default target is 100 columns.
`./abyss b-fmt` | Rebuild the native formatter after changing `pods/fmt`.
`./abyss doc [--format md|html|both] [--out DIR|-] [--title NAME] <entry.a>` | Generate Markdown and Abyss-styled HTML API documentation from `---` doc comments.
`./abyss b-doc` | Rebuild the native `abyssdoc` binary after changing `pods/doc`.
`./abyss b-abyssls` | Build the language server in `tmp/abyssls`. `./abyss install` installs it with the toolchain.
`./abyss test-abyssls` | Test editor diagnostics, navigation, and standard I/O framing against the shared compiler.
`abysslang/abyss-editors` | Separate repository holding unified Abyss & Seal editor integrations (VS Code, Helix, Neovim, Zed) and cross-platform installers (`install.sh`, `install.ps1`). Keep it in sync when grammar, `abyssls`, or Seal syntax changes.
`./abyss sonar <cmd>` | Sonar package manager (or invoke `./sonar` directly): `init`, `add`, `update`, `vendor`, `build`, `run`, `test`, `seal`.
`./abyss sonar-test` | Run Sonar automated unit and integration test suite.
`./abyss wasm` | Build the WebAssembly compiler with embedded core and std pods (`dist/abyssc.wasm`).
`./abyss release [n]` | Build full release packages in `dist/` (Linux tar.gz, Windows zip, Wasm, SHA256).

---

## 4. Package & Pod Management with Sonar (`tools/sonar/` and `./sonar`)

Sonar is the official package manager, registry client, and polyglot build orchestrator for Abyss. Packages in Abyss are known as **Pods**, defined by a `pod.json` manifest. The core compiler remains decoupled and agnostic of pod manifests.

### Official Installers
- **Linux / macOS:** `curl -fsSL https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.sh | bash`
- **Windows (PowerShell):** `irm https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.ps1 | iex`

### CLI Subcommands
- `sonar new <name>`: Create a `<name>/` directory with a starter `pod.json` and `main.a`.
- `sonar init [name]`: Initialize a standard `pod.json` manifest and create `main.a` if missing.
- `sonar` writes `.abyss/CACHEDIR.TAG` automatically when creating the project cache directory.
- `sonar add <pod> [ver]`: Query the `abyss-index` registry, add the pod to `dependencies`, clone Git repo, and vendor dependencies.
- `sonar update`: Pull latest pod definitions from the central `abyss-index` repository.
- `sonar vendor`: Resolve dependencies and vendor them into `.abyss/sonar/vendor/`.
- `sonar build [src] [out]`: Build into `.abyss/sonar/bin/<pod>` by default and report the time and path on stderr.
- `sonar run [src] [-- args...]`: Execute a pod, forward arguments after `--`, and propagate its exit status.
- `sonar test [target]`: Discover and run test suites. Maps the `test` pod and the pod under test.
- Use `-O0` through `-O3` and `--backend c99|elf` with `build`, `run`, and `test`. Use `--backend vm` or `--backend jit` with `run` and `test` for direct execution without native C dependencies.
- `sonar help` lists shared build options, and `sonar help <command>` shows the same generated help as `sonar <command> --help`. Use `.in_overview()` for shared options from the CLI schema and `find_command` for name and alias lookup.

### Pod Manifest (`pod.json`)
```json
{
  "name": "my-app",
  "version": "1.0.0",
  "entry": "src/main.a",
  "dependencies": {
    "json": {
      "version": "^0.1.0",
      "git": "https://github.com/abysslang/abyss.git",
      "subdir": "pods/json"
    },
    "math": {
      "version": "^1.2.0",
      "path": "../local_libs/math"
    },
    "raylib_native": {
      "version": "^5.0.0",
      "path": "./deps/raylib_native"
    }
  },
  "c_build": {
    "sources": ["native/helper.c"],
    "include_dirs": ["native/include"],
    "c_flags": ["-O3"],
    "ld_flags": ["-lraylib", "-lGL", "-lm", "-lpthread", "-ldl"]
  }
}
```

### Core Architecture & Invariants
1. **Minimal Version Selection (MVS) & Elm-Style Conflict Detection**:
   - Transitive dependencies are traversed recursively.
   - For dependencies sharing the same major version, Sonar selects the minimum sufficient version (MVS: highest required minor/patch).
   - Incompatible major versions (e.g., `^1.0.0` vs `^2.0.0`) trigger immediate strict compilation errors.
2. **Circular Dependency Handling**:
   - DFS active-stack tracking detects mutual cycles (`A <-> B`) cleanly without infinite recursion.
3. **Polyglot & C Wrappers**:
   - Pods can contain native C sources (`.c`, `.h`).
   - Sonar stages generated C and native objects under `.abyss/sonar/tmp/` and links them with the specified `ld_flags`.
   - Git pods from the same URL share a shallow cache in `.abyss/sonar/cache/git/`; Sonar checks out only the requested subtrees.
4. **Compiler Module Flags**:
   - `-I <dir>`: Generic search directory for module imports.
   - `--map <prefix>=<path>`: Generic path remapping for module namespaces.

---

## 5. Modern Testing Framework (`pods/test`)

Abyss features an integrated unit testing and assertion framework built around compile-time reflection, ANSI color diagnostics, and non-fatal context tracking.

### Core Modules & Primitives
- **Import:** `testing :: import("test")`
- **Fatal Assertions:** Standalone functions that halt test execution immediately on failure (`assert_eq(T, actual, expected, hint)`, `assert_str_eq(actual, expected, hint)`, `assert_null(T, ptr, hint)`, etc.) with colored diffs and type names via `info(T).name`.
- **`Test` Context:** Non-fatal assertions attached to `t &Test` (`t.assert_eq`, `t.assert_str_eq`, `t.assert_true`, etc.) that collect all assertion failures within a test case without premature exit.
- **`Suite` Runner:** Registers and executes test cases (`suite.add("name", test_func)`), tracks passed/failed counts, prints formatted status lines (`✓`/`✗`), and exits with appropriate process exit code via `suite.run_and_exit()`.

### Example Test Suite (`tests/test_example.a`)
```abyss
Arena :: import("std").alloc.Arena
Suite :: import("test").Suite
Test :: import("test").Test
assert_eq :: import("test").assert_eq
assert_str_eq :: import("test").assert_str_eq
assert_true :: import("test").assert_true

test_math_operations :: fn(t &Test) {
    t.assert_eq(i32, 2 + 2, 4, "addition must be correct")
    t.assert_true(10 > 5, "inequality check")
}

test_type_reflection :: fn(t &Test) {
    t.assert_str_eq(info(i32).name, "i32", "")
    type_name := info(Point).name
    t.assert_str_eq(type_name, "Point", "")
}

main :: fn() {
    arena := Arena.new(4096)
    suite := Suite.new(&arena, "My Test Suite")
    suite.add("math_operations", test_math_operations)
    suite.add("type_reflection", test_type_reflection)
    suite.run_and_exit()
    arena.destroy()
}
```

---

## 6. Modern SIMD Vector Pod (`pods/simd`)

The SIMD pod (`pods/simd`) implements fixed-width vectors and lane operations in Abyss. Exact scalar math calls the platform math library through typed `extern fn` declarations. The fast variants use Abyss approximations where applicable.

### Modular Architecture
- `pods/simd/simd.a`: Entry point re-exporting the entire public API.
- `pods/simd/vector.a`: Generic `Simd(T, cmpt N u64)` struct, memory layout, arithmetic, logic, and transcendental math.
- `pods/simd/mask.a`: `SimdMask(cmpt N u64)` boolean predicate masks and lane manipulation.
- `pods/simd/math.a`: Functional math API wrappers (`sin(v)`, `cos_fast(v)`, `exp(v)`, etc.).
- `pods/simd/aliases.a`: Standard vector types (`f32x4`, `f32x8`, `f64x2`, `f64x4`, `i32x4`, `i32x8`, `u32x4`, `u32x8`, `i64x2`, `i64x4`, `i16x8`, `u16x8`, `i8x16`, `u8x16`, `m2`, `m4`, `m8`, `m16`).
- `pods/simd/scalar.a`: Scalar math ABI declarations and approximations in Abyss.

### Vector Operations & APIs
- **Constructors:** `splat(val)`, `from_array(arr)`, `zero()`, `load(ptr)`, `store(ptr)`
- **Lane Access:** `get(idx)`, `set(idx, val)`, `extract(idx)`, `insert(idx, val)`, `reverse()`
- **Vector Arithmetic:** `add`, `sub`, `mul`, `div`, `neg`, `abs`, `min`, `max`, `clamp(low, high)`, `fma(b, c)`
- **Bitwise Logic (Integer):** `bit_and` / `and_`, `bit_or` / `or_`, `bit_xor` / `xor_`, `bit_not` / `not_`
- **Horizontal Reductions:** `sum()`, `product()`, `reduce_min()`, `reduce_max()`, `dot(other)`
- **Comparisons & Masks:** `cmp_eq` / `cmpeq`, `cmp_ne` / `cmpne`, `cmp_lt` / `cmplt`, `cmp_le` / `cmple`, `cmp_gt` / `cmpgt`, `cmp_ge` / `cmpge`
- **Mask Predicates:** `mask.all()`, `mask.any()`, `mask.none()`, `mask.count_ones()`, `mask.get(idx)`, `mask.set(idx, val)`
- **Selection:** `Simd(T, N).select(mask, on_true, on_false)` chooses lane values based on boolean mask.
- **Target Features:** `abyss_simd_cpu_features()` reports portable and target baseline flags.
- **Dual-Precision Vector Math:**
  - **System math:** `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `atan2`, `exp`, `exp2`, `ln`, `log2`, `log10`, `pow`, `sqrt`, `rsqrt`, `cbrt`, `hypot`, `sinh`, `cosh`, `tanh`
  - **Fast variants:** `sin_fast`, `cos_fast`, `tan_fast`, `exp_fast`, `ln_fast`, `rsqrt_fast`

### Example SIMD Usage
```abyss
f32x4 :: import("simd").f32x4
f64x2 :: import("simd").f64x2
i32x4 :: import("simd").i32x4
Simd :: import("simd").Simd
sin_fast :: import("simd").sin_fast
rsqrt_fast :: import("simd").rsqrt_fast

run_simd :: fn() {
    a := f32x4.splat(1.5)
    b := f32x4.splat(2.0)
    c := a.fma(b, f32x4.splat(0.5))
    total := c.sum()

    s_fast := c.sin_fast()
    s_fn := sin_fast(c)
    inv_root := rsqrt_fast(c)

    mask := a.cmp_lt(b)
    chosen := f32x4.select(mask, a, b)
}
```

---

### Nominal compiler IDs

Use the scalar `enum u32` IDs in `compiler/nexus/id.a` for compiler references. Each ID provides `new(raw)`, `value()`, `is_none()`, and `is_some()`. Zero and the high bit are valid IDs. Use `Id.none` for the reserved maximum value and `SideTable(Key, Value)` for dense metadata keyed by an ID. Convert to raw words at packed storage boundaries.

## 7. C ABI Interoperability & Two-Way FFI

Abyss features first-class, two-way C ABI interoperability, enabling Abyss programs to call foreign C libraries and export Abyss functions with unmangled C linker symbols.

### 7.1 Foreign C Function Declarations (`extern fn`)

Foreign C functions are declared using the `extern fn` syntax without a function body:

- **Standard declaration** (uses binding identifier as C linker symbol):
  ```abyss
  puts :: extern fn(s &u8) i32
  ```

- **Custom C linker symbol** (binds an arbitrary C linker symbol name):
  ```abyss
  print :: extern "printf" fn(s &u8) i32
  c_cos :: extern "cos" fn(x f64) f64
  ```

- **Parameter styles**:
  - **Named parameters**:
    ```abyss
    add :: extern fn(a, b i32) i32
    ```
  - **Anonymous parameters** (type only, no identifier):
    ```abyss
    add :: extern &fn(i32, i32) i32
    print_str :: extern &fn(&u8) i32
    ```

### 7.2 Two-Way C ABI: Exporting Abyss Functions to C

Abyss functions can be exported to foreign C code with unmangled C symbols by defining an `extern fn` with a block body `{ ... }`:

```abyss
-- Exported with C symbol 'abyss_add'
abyss_add :: extern fn(a, b i32) i32 {
    a + b
}

-- Exported with custom C linker symbol 'my_custom_c_func'
compute :: extern "my_custom_c_func" fn(x i32, y i32) i32 {
    x * 2 + y
}
```

The C backend emits an unmangled C function definition matching standard C calling conventions, directly callable by external C code or dynamic linkers. The interpreter dispatches internal calls directly to AIR functions.

### 7.3 Extern Structs & C Memory Layout (`extern struct`)

Declare C-compatible structs using `extern struct`:

```abyss
Point :: extern struct {
    x i32
    y i32
}

Header :: extern struct {
    magic u32
    flags u16
    tag   u8
}
```

- **Strict Declaration Order**: Unlike standard Abyss structs (which may reorder fields for optimal packing), `extern struct` strictly preserves field declaration order without sorting.
- **Natural C Alignment & Padding**: Follows standard platform C ABI alignment and padding rules (e.g. System V AMD64 / Windows x64).
- **FFI Cleanliness**: Can be passed directly by value or by reference across foreign C boundaries.

### 7.4 Function Type Alias Disambiguation

Use `&fn(A, B) R` for a function pointer type and bind it to a name to make an alias. Its parameters are types without names. A `fn` definition requires named parameters and a body; imported signatures use `extern fn` with names or `extern &fn` with types.

```abyss
Callback :: &fn(i32) bool
BinaryOp :: &fn(i32, i32) i32
UnaryOp  :: &fn(i32) i32

-- Using function type aliases in signatures:
apply :: fn(cb Callback, val i32) bool {
    cb(val)
}
```

### 7.5 Runtime Boundaries

- Use `extern "module" "name" fn(...)` for a WASI import. Define platform entry points and ABI shims with exported Abyss functions. Only `extern` definitions are public in emitted native objects.
- Keep hosted process argument state in `std.sys.process`. The C backend emits the hosted entry adapter; WASI startup and freestanding memory routines are in `std.sys.start.wasi` and `std.sys.memory.wasi`.
- Keel's interpreter accepts an optional host callback. Keel supplies bindings in `pods/keel/host`, where the native bridge loads libffi at runtime without using libffi headers.
- On Linux x86-64, `abyssc r --jit` executes AIR as machine code, with `-O0` by default. Use `--interp` to select interpretation explicitly. Both honor `-O0` through `-O3`; compile-time execution still uses the interpreter.
- Test shared fixtures through C99, the interpreter, ELF, and JIT on Linux x86-64. `./abyss test` checks JIT output at `-O0` and `-O2`; `./abyss test-all` covers every preset. Use `./abyss test jit` for loader and ABI regressions. Bootstrap compares C and ELF output from the JIT against the fixed points.
- Use `memcpy` to copy the bits of an ABI pointer or scalar between equal-size storage types when a numeric cast would change its value.

### 7.6 Strict FFI Constraints & Type Diagnostics

- **No Generics in Extern Functions**: External C functions cannot have generic type parameters (`T type`). Generic extern declarations trigger a compile-time error: `external functions cannot be generic`.
- **No Variadics (`...`)**: C-style variadic arguments (`...`) are strictly prohibited in function declarations: `variadic parameters are not supported; use tuples for type-safe formatting`.
- **Fixed-Width Primitives**: Abyss uses explicit fixed-width types (`i8`..`i128`, `u8`..`u128`, `f32`, `f64`, `bool`, `&u8`). Using C type names (`int`, `char`, `short`, `long`, `float`, `double`, `unsigned`, `void`, `size_t`) triggers helpful diagnostic suggestions (e.g. `unknown type 'int'; did you mean 'i32'?`).

### 7.7 Native C Headers

Bind functions and native types to the target header that declares them:

```abyss
File :: extern ["stdio.h"] "FILE" struct {}
tmpfile :: extern ["stdio.h"] fn() &File
fclose :: extern ["stdio.h"] fn(&File) i32

Division :: extern ["stdlib.h"] "div_t" struct {
    quot i32
    rem  i32
}

divide :: extern ["stdlib.h"] "div" &fn(i32, i32) Division
end_of_file :: fn() i32 { compiler.c_value("stdio.h", "EOF", i32) }
```

- Use a quoted relative header path inside brackets. Functions may omit the C name when it matches the binding. Header imports have no body.
- Native type declarations need a C typedef name or a tag such as `"struct timespec"`. An empty body keeps the type opaque. Declared fields use their actual C names, and the target C compiler supplies the complete layout. Reflection identifies the view as `TypeKind.c_type`.
- `compiler.c_value("header.h", "NAME", T)` reads a target header's macro, enum constant, or declared value as a fixed-width integer. Use a native function when naming a value for reuse. Header values and native type layouts require hosted native output and cannot be evaluated by `cmpt`.
- Use `Void :: typeof({})` and `&Void` for a C `void *`. Prefer header declarations over hand-maintained signatures or sizes when writing a new native binding.

---

## 8. Extended References

Read these detailed documents when implementing complex features:
- [Compiler Architecture & Codebase Layout](./references/architecture.md): Subsystems, pipeline phases, Nexus data structures, and bootstrap invariants.
- [Grammar & Syntax Reference](./references/grammar.md): Full formal grammar, expressions, types, and compiler internals.
- [Idiomatic Patterns & Standard Library](./references/idioms.md): Detailed recipes for `Str`, `Maybe`, `List`, memory ownership, and error handling.
- [Native Threads](./references/threading.md): Typed workers, capture rules, mutexes, and lifecycle.
