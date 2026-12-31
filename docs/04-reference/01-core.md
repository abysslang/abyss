# Core Primitives

The `core` pod is the foundation of the standard library: allocation-free string views, optional and result containers, slices, ranges, iterators, and the records used by reflection. Every symbol here is injected by `core/prelude` and `std/prelude`, so **no `import` is needed**.

```abyss
main :: fn() {
    text: Str = "the deep"
    print(text.len)

    value := Maybe(i32).some(42)
    if value.is_some() {
        print(value.unwrap())
    }
}
```

---

## 1. The Zero-Import Prelude

`core/prelude` and `std/prelude` are loaded into every file. These names are always in scope:

| Symbol | Purpose |
| :--- | :--- |
| `Str`, `CharIter` | UTF-8 string view and its code-point iterator. |
| `Maybe(T)` | Optional value with comptime niche optimization. |
| `NonNull(T)` | Non-null pointer wrapper enabling niche-optimized `Maybe(NonNull(T))`. |
| `NonZero(T)` | Non-zero integer wrapper enabling niche-optimized `Maybe(NonZero(T))`. |
| `Err(T)`, `err(value)` | Distinct error wrapper and constructor helper for structural tagged unions (e.g., `Str \| Err(Str)`). |
| `true`, `false` | Boolean prelude constants (`1 == 1` and `1 != 1`). |
| `eq(a, b)` | Structural equality helper used by `match` (dispatches to `T.eq` when defined). |
| `or_step` | Structural unwrap helper used by the `or` operator (`as_union()` / `is_some()` + `unwrap()`). |
| `Slice(T)` | Non-owning contiguous view. |
| `range(first, end)` | Half-open range of inferred integer type. |
| `count()`, `count_as(T)` | Zero-based counters. |
| `Iterator(T)`, `RefIterator(T)` | Structural iteration protocols. |
| `SourceLocation` | Record for `source_location()`. |
| `compiler` | [Compiler services](07-compiler-services.md) with short aliases in the prelude. |
| `TypeInfo`, `FieldInfo`, `StructField`, `TypeKind` | Reflection and `struct_type` descriptor records. |
| `Dyn(Iface)`, `dyn(Iface, &val)`, `vtable_of(Iface, T)` | Zero-cost static vtable fat pointers with generated forwarding methods (supports tuples like `(Writer, Reader)` and unlimited arity). |
| `Vec`, `List`, `Map`, `Set`, `Worklist` | Standard collections. |
| `Arena`, `GC` | Default arena and conservative mark-sweep GC heap types. |
| `List`, `AList`, `GList`, `Map`, `AMap`, `GMap`, `Set`, `ASet`, `GSet`, `AString`, `GString` | Allocator-parameterized collections and `Arena`/`GC` string aliases. |
| `fall` | Abort with an explicit location, as in `fall(source_location())`. |
| `print`, `printf` | Formatted output. |

Importing a module does not re-export these names; they are already visible, and a module you import is not required to declare them.

## 2. `Str`

`Str` is a pointer and a length. It is not null-terminated, it may contain NUL bytes, and its length is `O(1)`:

```abyss
Str :: struct {
    ptr &u8
    len u64
}
```

```abyss
main :: fn() {
    message := "hello, Abyss"
    print(message.len)
    print(message.starts_with("hello"))
    print(message.ends_with("Abyss"))
    print(message.sub(7, 5))
    print(message.eq("hello, Abyss"))
}
```

### Full `Str` API

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `size` | `fn() u64` | Size of `Str` in bytes (`16`). |
| `new` | `fn(ptr &u8, len u64) Str` | Build from a pointer and length. |
| `empty` | `fn() Str` | The null/zero-length view. |
| `of` | `fn(s &u8 or Str) Self` | From a C string (`&u8`) or identity on a `Str`. |
| `sub` | `fn(self &Self, start u64, len u64) Str` | A view `len` bytes from `start`. |
| `eq` | `fn(self &Self, b Str) bool` | Byte-wise equality. |
| `starts_with` | `fn(self &Self, prefix Str) bool` | Prefix test. |
| `ends_with` | `fn(self &Self, suffix Str) bool` | Suffix test. |
| `trim_quotes` | `fn(self &Self) Str` | Strips a surrounding `"` or `` ` `` pair. |
| `iter`, `chars` | `fn(self &Self) CharIter` | Code-point iteration. |
| `char_count` | `fn(self &Self) u64` | Number of code points. |
| `char_at` | `fn(self &Self, n u64) Maybe(u32)` | The `n`-th code point, or `none`. |

There is no `slice`, `contains`, or `find` method. Use `sub`, `starts_with`, `ends_with`, `eq`, and `CharIter` for everything else.

### `CharIter`

`CharIter` walks UTF-8 code points:

```abyss
main :: fn() {
    it := "abя".chars()
    while it.has_next() {
        point := it.next()
        if point.is_some() {
            print(point.unwrap())
        }
    }
}
```

| Member | Signature |
| :--- | :--- |
| `new` | `fn(ptr &u8, len u64) Self` |
| `next` | `fn(self &Self) Maybe(u32)` |
| `has_next` | `fn(self &Self) bool` |

## 3. `Maybe(T)`

`Maybe(T)` is the type-safe replacement for null pointers and sentinel codes:

```abyss
divide :: fn(a i32, b i32) Maybe(i32) {
    if b == 0 {
        ret Maybe(i32).none()
    }
    Maybe(i32).some(a / b)
}

main :: fn() {
    print(divide(10, 2).unwrap_or(0))
    print(divide(10, 0).unwrap_or(0))
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `some` | `fn(value T) Self` | Wrap a value. |
| `none` | `fn() Self` | No value. |
| `is_some` | `fn(self &Self) bool` | Is a value present? |
| `is_none` | `fn(self &Self) bool` | Is the container empty? |
| `unwrap` | `fn(self &Self) T` | The inner value. Traps if empty. |
| `unwrap_ref` | `fn(self &Self) &T` | Live pointer to the inner value without copying. Traps if empty. |
| `unwrap_or` | `fn(self &Self, fallback T) T` | The value, or `fallback`. |

`Maybe(T)` stores its payload in a private `value` field of type `MaybeSome(T) | MaybeNone`, so external code accesses it exclusively through its methods (`is_some`, `is_none`, `unwrap`, `unwrap_ref`, `unwrap_or`) and nested `Maybe(Maybe(T))` or `Maybe(A | B)` values never flatten.

Because the compiler applies compact tags (`u8`/`u16`/`u32`), zero-payload `tag_only` representation, and recursive niche optimization directly to all tagged unions:

- `bool | None` (and `Maybe(bool)`, `Maybe(Maybe(bool))`, `Maybe(Maybe(Maybe(bool)))`) is `1` byte,
- `NonNull(U) | None` matches `&U` (via `__niche__ :: .(0, 1)`),
- `NonZero(U) | None` matches `U` for `u8`–`u128` and `i8`–`i128` (via `__niche__ :: .(0, 1)`),
- sparse `enum`s, structs/arrays containing niche fields, and inner union tags propagate niches automatically,
- all-ZST unions (like `ErrA | ErrB | ErrC` or `Maybe(unit)`) take only a compact tag (`1` byte up to 256 members), and
- custom single-field wrapper types can declare their own invalid range with `__niche__ :: .(start, count)`.

Nullable raw pointers (`&T`), `Str`, integers, floats, structs without niches, and full enums fall back to compact tagged layout (e.g., `Maybe(i8)` is `2` bytes, `i8 | Err(bool)` is `2` bytes), so `Maybe(&i32).some(null()).is_some()` remains `true`.

### `NonNull(T)` and `NonZero(T)`

`NonNull(T)` wraps a guaranteed non-null `&T` pointer (from `core/pointer`, in the prelude):

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(ptr &T) Maybe(Self)` | Returns `none()` if `ptr == null()`. |
| `new_unchecked` | `fn(ptr &T) Self` | Wraps `ptr` without checking. |
| `as_ptr` | `fn(self &Self) &T` | Returns the underlying non-null pointer. |
| `eq` | `fn(self &Self, other Self) bool` | Pointer equality. |

`NonZero(T)` wraps a guaranteed non-zero signed or unsigned integer (from `core/nonzero`, in the prelude):

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(value T) Maybe(Self)` | Returns `none()` if `value == 0`. |
| `new_unchecked` | `fn(value T) Self` | Wraps `value` without checking. |
| `get` | `fn(self &Self) T` | Returns the underlying non-zero integer. |
| `eq` | `fn(self &Self, other Self) bool` | Integer equality. |

## 4. `Err(T)` and `err(value)`

Return errors directly inside structural tagged unions (`T | InputError`). When the error payload could collide with the success type (such as `Str` and `Str`, or `i64` and `i64`), wrap the error type in `Err(T)` and construct it with the prelude helper `err(value)`:

```abyss
parse_port :: fn(port_str Str) u16 | Err(Str) {
    if port_str.len == 0 {
        ret err("empty")
    }
    8080
}

main :: fn() {
    result := parse_port("")
    if is(result, Err(Str)) {
        print((result as Err(Str)).get())
    }
}
```

| Symbol / Member | Signature | Notes |
| :--- | :--- | :--- |
| `err` | `fn(value T: type) Err(T)` | Construct an `Err(T)` with `T` inferred from `value`. |
| `Err(T).new` | `fn(value T) Self` | Wrap an explicit error payload `T`. |
| `Err(T).get` | `fn(self &Self) T` | Return the wrapped error payload. |

Because `Err(unit)` is zero-sized, unions such as `bool | Err(unit)` (`1` byte) and `NonNull(T) | Err(unit)` (`info(&T).size`) automatically receive niche optimization. Read the payload with `match` or `is` followed by `as`.

## 5. `Slice(T)`

`Slice(T)` is a pointer-plus-length view over memory someone else owns. It is the same type as `[]T`:

```abyss
main :: fn() {
    data: [5]i32 = .[10, 20, 30, 40, 50]
    view := Slice(i32).new(&data[1], 3)
    print(view.get(0))
    print(view.contains(30))
    print(view.position(40).unwrap_or(0))
    print(view.sub(1, 2).get(0))
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(ptr &T, len u64) Self` | Build a view. |
| `empty` | `fn() Self` | Null, zero-length view. |
| `get` | `fn(self &Self, idx u64) T` | Read one element. |
| `sub` | `fn(self &Self, start u64, len u64) Self` | Narrow the window. |
| `chunks` | `fn(self &Self, width u64) Chunks(T)` | Fixed-width chunk iterator. |
| `equals` | `fn(self &Self, other Self) bool` | Element-wise equality. |
| `position` | `fn(self &Self, value T) Maybe(u64)` | Index of the first match. |
| `contains` | `fn(self &Self, value T) bool` | Membership test. |
| `dedup` | `fn(self &Self) Self` | Compacts equal neighbors in place and returns the shortened view. |
| `iter` | `fn(self &Self) Iterator(T)` | Value iterator. |
| `iter_ref` | `fn(self &Self) RefIterator(T)` | Pointer iterator. |

`Chunks(T)` exposes `ptr`, `len`, `width`, `index`, and `next()` returning `Maybe(Slice(T))`.

The prelude functions `as_slice(&value)`, `iter(&value)`, and
`iter_ref(&value)` borrow arrays or delegate to the corresponding method on
a nominal collection. `iter(&value)` returns the borrowed iterator unchanged
if it already has a `next()` method. A slice or array iterator does not own
the referenced storage. Use `array_len(value)` for a fixed array's length.

## 6. Integer Ranges and Counters

`range(first, end)` includes `first` and excludes `end`. It infers its integer element type from `first`; use `range(0 as u64, end)` to start at zero with a `u64` counter:

```abyss
main :: fn() {
    for i in range(0, 5) {
        print(i)
    }
}
```

The legacy `Range` type is still available for `i32` bounds:

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(start i32, end i32) Self` | Half-open `[start, end)`. |
| `next` | `fn(self &Self) Maybe(i32)` | Next integer. |

Fields are `current i32` and `end i32`.

`count()` yields successive `u64` values from zero. Use `count_as(T)` to select another fixed-width integer type. The counter wraps on overflow and never exhausts. In `for index, value in count(), items`, exhaustion of `items` ends the loop.

## 7. Iterators

`Iterator(T)` yields values and `RefIterator(T)` yields pointers. Any type with `next(self &Self) Maybe(T)` can be iterated with `for`:

```abyss
main :: fn() {
    values: [3]i32 = .[1, 2, 3]
    it := values.iter()
    print(it.peek().unwrap_or(0))
    it.skip(1)
    print(it.remaining())
    print(it.next().unwrap_or(0))
}
```

Both types share the same members:

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(ptr &T, len u64) Self` | Over a raw buffer. |
| `next` | `fn(self &Self) Maybe(T)` (`Maybe(&T)` for `RefIterator`) | Advance. |
| `has_next` | `fn(self &Self) bool` | Anything left? |
| `is_done` | `fn(self &Self) bool` | Exhausted? |
| `peek` | `fn(self &Self) Maybe(T)` (`Maybe(&T)`) | Look without advancing. |
| `skip` | `fn(self &Self, n u64)` | Advance up to `n`. |
| `reset` | `fn(self &Self)` | Restart. |
| `remaining` | `fn(self &Self) u64` | Count left. |

## 8. Reflection Records

`info(T)` returns `&TypeInfo()`; `FieldInfo` describes one field or variant:

```abyss
TypeKind :: enum u8 {
    unknown, infer, untyped_int, untyped_float, int, uint, float, bool,
    ptr, type_, unit, func, never, struct_, array, error, nominal,
    enum_, union_, tuple, string, c_type
}

TypeInfo :: fn() type {
    struct {
        id           u32
        size         u64
        name         Str
        kind         TypeKind
        bits         u32
        length       u64
        fields       &&FieldInfo()
        field_count  u64
        element      &TypeInfo()
        members      &&TypeInfo()
        member_count u64
        params       &&TypeInfo()
        param_count  u64
        result             &TypeInfo()
        is_extern          bool
        has_private_fields bool
    }
}

FieldInfo :: fn() type {
    struct {
        name      Str
        type_info &TypeInfo()
        value     u64
    }
}
```

`size` measures bytes, including padding. `info(T).type` is a static type projection. The methods on `TypeInfo()` are ordinary core code.

| Method | Result |
| --- | --- |
| `iter()` | An `Iterator(&FieldInfo())` over visible fields or enum variants. |
| `field(name)` | A `Maybe(&FieldInfo())` containing the named field if present. |
| `is_integer()` | Whether the kind is a signed, unsigned or untyped integer. |
| `is_numeric()` | Whether the kind is an integer or float. |
| `is_atomic()` | Whether the allocator can treat the value as containing no managed references. Hidden fields force a conservative result. |

Use `id` to compare types, `name` for display, `bits`/`length` for widths, and `value` for enum variant values. See [Comptime & Metaprogramming](../03-the-guide/07-comptime-and-metaprogramming.md) for how to drive code generation from these records.

## 9. `SourceLocation` and Target Info

```abyss
SourceLocation :: struct {
    file   Str
    line   u32
    column u32
}
```

`source_location()` produces one at compile time. `core/target` reports the build target:

| Symbol | Value |
| :--- | :--- |
| `Os` | `enum u8 { linux, darwin, windows, wasi, freestanding }` |
| `Arch` | `enum u8 { x86_64, aarch64, wasm32 }` |
| `Target` | `struct { os Os, arch Arch, ptr_bits u8 }` |
| `target` | Compile-time `Target` constant. |

```abyss
target :: import("core").target

main :: fn() {
    if target.target.os == target.Os.linux {
        print("linux")
    }
    print(target.target.ptr_bits)
}
```

---

[Previous: C Interoperability](../03-the-guide/09-c-interop.md) | [Next: Collections →](02-collections.md)
