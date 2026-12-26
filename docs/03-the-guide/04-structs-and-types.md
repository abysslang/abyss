# Structs & Data Types

Structs, tuples, enums, and tagged unions are the four ways an Abyss program describes data. Each is a plain value with an explicit layout, and each maps directly onto a C99 type in the backend.

```abyss
Point :: struct {
    x i32
    y i32
}

Shape :: enum { circle, square, triangle }

main :: fn() {
    origin: Point = .{ x: 0, y: 0 }
    print(origin.x)

    shape := Shape.square
    print(shape as u32)
}
```

Everything here is a value: it is copied when assigned, passed, or returned, and the compiler lays it out with natural alignment and no hidden bookkeeping.

---

## 1. Structs

A struct lists its fields with `name Type` pairs. Fields sharing a type may be grouped:

```abyss
User :: struct {
    id        u64
    name      Str
    is_active bool
}

Rect :: struct {
    x, y, w, h i32
}
```

There are no colons between a field name and its type, and fields are separated by newlines or commas. `x: i32` and `x i32;` are both errors.

Functions declared inside the braces are namespaced to the struct and become methods or constructors. See [Functions & Methods](03-functions-and-methods.md) for the `self` receiver rules and `Self`.

```abyss
Circle :: struct {
    radius f64

    new :: fn(radius f64) Self {
        .{ radius: radius }
    }

    area :: fn(self &Self) f64 {
        3.141592653589793 * self.radius * self.radius
    }
}

main :: fn() {
    c := Circle.new(2.0)
    print(c.area())
}
```

### Layout

A struct contains exactly the fields you declare, in the order you declare them, with the target's natural alignment and padding. There is no vtable, no reference count, and no padding beyond what alignment requires. An empty struct becomes a single dummy byte in the emitted C so that it has a non-zero size, as C requires.

## 2. Constructing Structs

Write the type directly before the dot or let the destination supply it. Both `p := Person.{ name: "John" }` and `p: Person = .{ name: "John" }` construct a `Person`. Keep the receiver adjacent to the dot. In `if ready .hot else .cold` the space starts the first branch.

### Contextual Dots

A leading dot selects a member of the expected type. It uses the same lookup as an explicit type qualifier. The compiler resolves the receiver before generating code. This also works for specialized types such as `Box(Mode)`.

```abyss
Mode :: enum { hot, cold }
Person :: struct { name Str }
Pair :: struct(Mode, Str)

accept :: fn(mode Mode, name Str) Pair { .(mode, name) }

main :: fn() {
    p := Person.{ name: "John" }
    pair := accept(.hot, .empty())
    backup := Pair.(.cold, p.name)
    modes := [2]Mode.[.hot, .cold]
    refs := [2]&Mode.[&modes[0], &modes[1]]
    pair = .(*refs[1], .empty())
    print(backup.1)
}
```

Annotations, assignments, arguments, returns, comparisons, aggregate elements and control-flow results can supply the expected type. A generic parameter can supply it once another argument or the result determines that parameter. In a union, qualify a name if more than one member provides it. Write `mode := Mode.hot` when the destination gives no type. A standalone `mode := .hot` is ambiguous. With a known `mode`, both `.hot == mode` and `mode == .hot` work. A call such as `.test()` needs a receiver type even when a global function named `test` exists.

In `[2]&Mode.[&a, &b]`, the qualifier is the whole array type `[2]&Mode`. This is equivalent to `([2]&Mode).[&a, &b]`. You can still build a value inside a type expression, as in `[1]@typeof(Person.{ name: "John" }).[.{ name: "Ana" }]`.

### Struct Fields

```abyss
User :: struct {
    id        u64
    name      Str
    is_active bool
}

main :: fn() {
    user: User = .{
        id: 101
        name: "Alex"
        is_active: true
    }
    print(user.name)
}
```

A struct literal must supply **every** field. A missing field is a compile error, which keeps values fully initialized and removes the classic C footgun of partially filled structs:

```abyss
-- ERROR: struct literal has wrong number of fields
partial: User = .{ id: 1 }
```

Fields can be listed on one line or one per line; newlines replace commas, so a vertical layout needs no trailing commas.

### Anonymous Structs

When no named type is needed, an unannotated literal infers a fresh anonymous struct type:

```abyss
main :: fn() {
    config := .{
        host: "127.0.0.1"
        port: 8080
    }
    print(config.host)
    print(config.port)
}
```

The literal is a value like any other, so it can be copied, returned, and stored:

```abyss
main :: fn() {
    a := .{ x: 1, y: 2 }
    b := a
    print(b.x + b.y)
}
```

## 3. Tuples

A structural tuple type is an ordered list of element types, such as `(i32, Str)`. Two structural tuples have the same type when their element types match in order. Naming one with a binding creates an alias. Use `struct(i32, Str)` to declare a distinct nominal tuple whose name comes from the binding.

```abyss
Pair :: struct(i32, Str)
IntPair :: (i32, i32)

min_max :: fn(a i32, b i32) IntPair {
    if a < b { .(a, b) } else { .(b, a) }
}

main :: fn() {
    .(low, high) := min_max(7, 3)
    print(low)
    print(high)

    pair: Pair = .(100, "text")
    print(pair.0)

    .(.(number, _), label) := .(pair, "result")
    print(number)
    print(label)
}
```

- Use `.(values)` for tuple literals, `.[values]` for arrays, and `.{ name: value }` for structs.
- Use `(T,)` for a one-element structural type (`(T)` is ordinary grouping). Empty structural `()` and anonymous non-`extern` `struct {}` both unify to `unit` (values `.()`, `.{}`, or `{}`). Named empty types such as `Tag :: struct {}` and `UnitNom :: struct()` remain distinct nominal marker types, while `extern struct {}` stays an opaque C type.
- Access elements by zero-based position: `.0`, `.1`, and so on. Reflection reports non-empty tuples as `TypeKind.tuple`, with element types in position order.
- A tuple literal can initialize a nominal tuple where the expected type is known. Once created, a nominal tuple value cannot be assigned to a structural tuple or a different nominal tuple with the same elements.

### Destructuring

Use the same dotted shapes on either side of a declaration. On the right they build a value. On the left they pick values out of it.

```abyss
Person :: struct { name Str, age i32 }
Pair :: struct(i32, i32)

main :: fn() {
    person: Person = .{ name: "Ada", age: 36 }
    .{ name } := person
    Person.{ age } := person
    copy: Person = .{ name, age }
    print(copy.name)

    pair := Pair.(2, 5)
    Pair.(left, right) := pair
    .(left, right) = .(right, left)
    print(left)

    scores := [2]i32.[10, 20]
    .[first, _] := scores
    [2]i32.[left, right] = scores
    print(first + right)
}
```

`:=` introduces local names after evaluating the source. `=` writes to existing destinations. Both evaluate the source once. For assignment, Abyss first evaluates destination addresses from left to right, then evaluates the source, then writes in pattern order. This also handles swaps of array elements and fields. In `.(i, xs[i]) = .(1, 9)` the subscript uses the original `i`.

| Shape | Inferred pattern | Qualified pattern | Rule |
| --- | --- | --- | --- |
| Tuple | `.(x, y)` | `Pair.(x, y)` | Match every position. |
| Struct | `.{ name }` | `Person.{ name }` | Select any subset by field name. |
| Fixed array | `.[a, b]` | `[2]i32.[a, b]` | Match the exact length. |

A qualifier checks the source type and can supply the expected type of a literal or factory call. A named struct or tuple must have the same nominal identity. Array types compare by length and element type. A slice has a runtime length, so it cannot satisfy a fixed array pattern.

Use `_` to discard a position. A single-element tuple pattern is `.(item)` and the empty one is `.()`. Tuple patterns and literals always need a dot, including at each nested level. Write `.(a, b) = .(b, a)` to swap values. Parentheses alone group one expression or form a tuple type such as `(T, U)`. An existing tuple can still be unpacked directly with `.(a, b) = pair`.

```abyss
main :: fn() {
    entry := .{ point: .(4, 7), rows: .[10, 20] }
    .{ point: .(x, y), rows: .[_, last] } := entry
    print(x + y + last)
}
```

Each name may appear only once in a pattern. A struct field binds under its own name. To choose another name, use a projection such as `title := person.name`. A colon in a struct pattern introduces a nested pattern. In a literal, `.{ name, age }` is shorthand for `.{ name: name, age: age }`.

## 4. Enums

An enum is a closed set of named integral constants. The backing integer type defaults to `u32` and can be chosen explicitly:

```abyss
Color :: enum { red, green, blue }

HttpStatus :: enum u16 {
    ok = 200
    not_found = 404
}

main :: fn() {
    print(Color.green as u32)
    print(HttpStatus.ok as u32)
}
```

- Variants are referenced as `EnumName.variant`.
- A variant without an explicit value takes the next integer; an explicit value sets the sequence from that point.
- Backing types must be integer types. Discriminant values must be compile-time integer constants (literals, constant bindings, or constant expressions), and both explicit and auto-incremented values are checked against the backing type range at compile time.
- Convert between an enum and its backing integer with `as` in either direction. Matching on an enum value is covered in [Control Flow](02-control-flow.md).

Enums can hold methods, which is how to attach behavior to a variant:

```abyss
Color :: enum {
    red, green, blue

    label :: fn(self &Self) Str {
        match *self {
            .red { "red" }
            .green { "green" }
            .blue { "blue" }
        }
    }
}

main :: fn() {
    print(Color.blue.label())
}
```

## 5. Tagged Unions

A tagged union is written as the set of types it may hold, joined with `|`. The compiler automatically picks the most compact layout:

- **Tag-only** when every member is zero-sized (e.g., `ErrA | ErrB | ErrC` is `1` byte up to 256 members).
- **Niche-optimized** when a single payloadful member has enough invalid bit patterns (niches) to hold all zero-sized members with zero extra bytes (e.g., `bool | None` is `1` byte, `NonNull(T) | None` matches `&T`).
- **Compact tagged** otherwise, using the smallest tag (`u8` up to 256 members, `u16` up to 65,536, else `u32`).

```abyss
Number :: i32 | bool

describe :: fn(value i32 | bool) Str {
    if @is(value, i32) { "int" } else { "bool" }
}

main :: fn() {
    n: Number = 42
    print(describe(n))
    print(describe(true))
}
```

There is no `union` keyword; the `|` type form is the tagged union. An unannotated value coerces into the union automatically (including implicit tail returns), and every payload shares the same aligned storage. When an error and success share the same type, wrap the error in `Err(T)` using the prelude helper `err(value)`:

```abyss
parse_name :: fn(raw Str) Str | Err(Str) {
    if raw.len == 0 { ret err("empty") }
    raw
}
```

### Niche Optimization & `__niche__`

The compiler discovers invalid bit patterns recursively across:

- `bool` (`2..255`, giving 254 free niches),
- sparse `enum` types (largest unused gap in the backing integer),
- inner tagged unions (unused niche slots or unused tag values),
- structs/tuples (best niche among their non-zero-sized fields) and fixed arrays (element 0's niche), and
- custom single-field wrappers that declare `__niche__ :: .(start, count)` as a compile-time `(u64, u64)` tuple:

```abyss
Percent :: struct {
    raw u8
    __niche__ :: .(101, 155)
}
```

Because `NonNull(T)` and `NonZero(T)` declare `__niche__ :: .(0, 1)`, unions like `NonNull(T) | Err(unit)` and `Maybe(NonZero(u32))` have zero tag overhead without hardcoding them in the compiler.

Introspect a union value with three builtins:

| Builtin | Returns | Use |
| :--- | :--- | :--- |
| `@is(value, T)` | `bool` | Does this value currently hold `T`? |
| `@tag(value)` | `u32` | Numeric discriminant (the member index). |
| `value as T` | `T` | Read the payload as `T` after a successful check. |

```abyss
main :: fn() {
    value: i32 | bool = true
    print(@is(value, i32))
    print(@is(value, bool))
    print(@tag(value))
    print(value as bool)
}
```

`match` reads a union more directly, optionally binding the unwrapped payload. See [Control Flow](02-control-flow.md) for the full pattern syntax and `or` unwrapping (`a: T = value or fallback`, `value as T or { ret }`):

```abyss
print_value :: fn(value i32 | bool) {
    match inner in value {
        i32  { print(inner) }
        bool { print(inner) }
    }
}

main :: fn() {
    print_value(7)
    print_value(true)
}
```

## 6. Type Introspection

Two builtins report types without running anything:

```abyss
main :: fn() {
    value := 42
    print(@type_name(@typeof(value)))   -- "i32"
    print(@sizeof(u64))                 -- 8
}
```

`@typeof(expr)` is the static type of `expr`, and `@type_name(T)` is its canonical name as a compile-time `Str`. Both are zero-cost. The full reflection surface — `@type_info`, `@field_type`, `@element_type`, and the `TypeInfo` record — is covered in [Comptime & Metaprogramming](07-comptime-and-metaprogramming.md).

## Idiomatic Summary

| Concept | Idiomatic Abyss | Avoid |
| :--- | :--- | :--- |
| **Fields** | `x i32` | `x: i32;` |
| **Struct literals** | `.{ x: 1, y: 2 }` | Named-argument constructors |
| **Tuple types & literals** | `(i32, Str)`, `struct(i32, Str)`, `.(1, "a")` | Mixing positional fields into `.{...}` |
| **Tuple destructuring** | `.(a, .(b, _)) := pair` | `(a, (b, _)) := pair` |
| **Enclosing type** | `Self` | Repeating the struct name |
| **Optional variants** | Tagged unions with `@is`/`match` | Untagged `void *` payloads |
| **Type name** | `@type_name(T)` | Hand-written name strings |

---

[Previous: Functions & Methods](03-functions-and-methods.md) | [Next: Pointers, Arrays & Memory →](05-pointers-and-memory.md)
