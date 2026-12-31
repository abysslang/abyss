# Compiler Services and Syntax

The prelude binds `compiler` to the [core compiler module](../../pods/core/compiler.a). Short names such as `info` and `import` are constant aliases. All use ordinary call syntax. You can rename them, re-export them or shadow them locally. Use a constant binding for a service handle. It has no runtime function address.

```abyss
read :: compiler.import
std :: read("std")
inspect :: compiler.info

main :: fn() {
    count: inspect(u32).type = 7
    print(inspect(count).name)
    print(compiler.info(count).size)
}
```

A direct alias preserves the source location of its call. A function that calls a service uses the location inside the function. See [Modules and Imports](../03-the-guide/08-modules-and-imports.md).

### Migrating existing code

The lexer rejects the former at-sign call prefix. Most calls keep their names. Update type queries and the less common constructors as follows.

| Previous operation | Current expression |
| --- | --- |
| Load a module | `std :: import("std")` |
| Query a type or value | `info(x)`, `info(x).type` |
| Read size, name or fixed array length | `info(T).size`, `info(T).name`, `info(T).length` |
| Select a field type | `T[name]` or `T[index]` |
| Construct a scalar type | `compiler.int(n)`, `compiler.uint(n)`, `compiler.float(n)` |
| Recover an element or a reflected type | `compiler.element_type(T)`, `compiler.type_from_id(id)` |
| Read a C header constant | `compiler.c_value("header.h", "NAME", u32)` |

If a local binding already uses a short name, qualify the call with `compiler`. For example, `compiler.info(u32).size` still works when a local function is called `info`.

---

## 1. Compiler services and type queries

| Expression | Arguments | Result | Notes |
| :--- | :--- | :--- | :--- |
| `import(path)` | compile-time `Str` | module value | Load a `.a` file and return its namespace. |
| `source_location()` | none | `SourceLocation` | Compile-time `file`, `line`, `column` (1-based). |
| `info(T).size` | type or value | `u64` | Size in bytes. Header types need native output. |
| `typeof(expr)` | one expression | `type` | Static type of `expr`. |
| `compiler.int(bits)`, `compiler.uint(bits)` | compile-time integer | `type` | Signed or unsigned integer type, with width 8, 16, 32, 64, or 128. |
| `compiler.float(bits)` | compile-time integer | `type` | Floating-point type with width 32 or 64. |
| `info(T).name` | type or value | `Str` | Canonical name of `T`. |
| `info(T)` | type or value | `&TypeInfo()` | Read-only reflection descriptor. |
| `info(x).type` | type or value | `type` | Reflected type of a static query. |
| `compiler.type_from_id(n)` | compile-time integer | `type` | Type with id `n`. |
| `S[name]` | struct or tuple, name or index | `type` | Field type by name or zero-based visible field index. |
| `compiler.element_type(X)` | array or pointer type | `type` | Element type of `[N]T` or `&T`. |
| `info(T).length` | one type | `u64` | Fixed array length, or zero for other types. |
| `has_method(T, "name")` | type, compile-time `Str` | `bool` | Whether the type declares an instance method with that name. |
| `compiler.member(T, "name")` | type, compile-time `Str` | member | Associated constant or method on `T`, sharing normal dot-lookup and visibility checks. |
| `compiler.static_ref(value)` | expression of type `T` | `&T` | Pointer to a static global initialized once before `main()`, unique per specialization/call site. |
| `compiler.struct_type(fields[, Template])` | `[N]`/`Slice` of `StructField` or `Forward(M)`, optional nominal template | `type` | Synthesize a struct with data fields or generated forwarding methods. Rejects duplicate names and invalid `type_id`s. |
| `compile_error(message)` | compile-time `Str` | none | Report a compile error at this expression. |
| `is(value, T)` | value, type | `bool` | Does the tagged union hold `T`? |
| `tag(value)` | tagged union value | `u32` | Discriminant index. |
| `memcpy(dest, src, bytes)` | two `&u8`, `u64` | none | Copy the specified byte count. |
| `compiler.c_value("h.h", "NAME", T)` | header, name, integer type | `T` | Read a C header value (hosted native). |
| `trap()` | none | none | Emit an unconditional trap. |

The numeric type constructors take one compile-time width. Use an integer literal or a value of an integer type at most 64 bits wide. The result is the same canonical type as its corresponding prelude name: for example, `compiler.uint(32)` and `u32` are interchangeable.

The checker validates argument counts and compile-time constraints at the call. Type queries leave their argument unevaluated. For a type `T`, `info(T).type` is `T` and `typeof(T)` is `type`. A runtime descriptor stores an integer identity for inspection. Use `compiler.type_from_id` only with a compile-time identity in the same compilation.

Use `for cmpt .(name, ty) in T` for typed field access. Use `for field in info(T).iter()` to inspect descriptors at runtime. See [Typed iteration](../03-the-guide/07-comptime-and-metaprogramming.md#2-typed-iteration).

```abyss
main :: fn() {
    flag: i32 | bool = true
    print(info(typeof(flag)).name)   -- name of the union type

    destination: [4]u8
    source: [4]u8 = .[1, 2, 3, 4]
    memcpy(&destination[0], &source[0], 4)
    print(destination[3])
}
```

## 2. Keywords and Prelude Names

| Keyword | Role |
| :--- | :--- |
| `fn` | Function definition; `&fn` introduces a function pointer type. |
| `struct` | Struct type (`struct { ... }`) or nominal tuple (`struct(...)`). |
| `enum` | Enum type. |
| `extern` | Foreign function, export, or C-layout struct or header binding. |
| `if`, `else` | Conditional expression. |
| `while` | Loop. |
| `for`, `in` | Iteration over an iterator or array. |
| `match` | Select an arm by value or union member type. Enums, unions and booleans allow exhaustive coverage without `else`. |
| `as` | Cast or union-member conversion. |
| `ret` | Early return. |
| `defer` | Run an expression when leaving the enclosing scope. |
| `break`, `cont` | Loop control (`cont` is skip-to-next; there is no `continue`). |
| `cmpt` | Compile-time evaluation of an expression or parameter. |
| `and`, `or`, `not` | Boolean logic. |

Boolean constants and scalar type names are ordinary bindings in `core/prelude`. They are available without imports and follow normal scope and shadowing rules.

| Prelude name | Role |
| :--- | :--- |
| `true`, `false` | Boolean constants (`1 == 1` and `1 != 1`). |
| `bool` | The boolean type. |
| `i8` … `i128`, `u8` … `u128` | Fixed-width signed and unsigned integers (8, 16, 32, 64, 128 bits). |
| `f32`, `f64` | Floating-point types. |
| `type` | The type of a type, used in parameters and return types. |
| `unit` | The type of an empty block and of a function result with no value. |

Two contextual names have special meaning:

| Name | Role |
| :--- | :--- |
| `Self` | The enclosing struct or enum type, inside a type body. |
| `self` | A first parameter with exactly this name makes the function a method. |

There is no `union`, `void`, `let`, `var`, `const`, `null`, `return`, or `continue` keyword. Use the prelude function `null()` for a null pointer. The tagged union is written with `|`, an omitted return type means no return value, and early exit uses `ret`.

## 3. Operators

### Precedence

From lowest to highest binding:

1. Assignment: `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=`
2. `or`
3. `and`
4. Comparison: `==`, `!=`, `<`, `<=`, `>`, `>=`
5. Bitwise or: `|`
6. Bitwise xor: `^`
7. Bitwise and: `&`
8. Shift: `<<`, `>>`
9. Term: `+`, `-`
10. Factor: `*`, `/`, `%`
11. Cast: `as`
12. Unary: `-`, `not`, `~`, `&`, `*`
13. Call: `(...)`, `[...]`
14. Member: `.`

### Arithmetic

`+`, `-`, `*`, `/`, `%`, unary `-`. Integer division truncates toward zero, so `7 / 2` is `3`.

### Bitwise

`&` (and), `|` (or), `^` (xor), `~` (unary complement), `<<` (left shift), `>>` (right shift).

### Comparison

`==`, `!=`, `<`, `<=`, `>`, `>=` produce `bool`.

### Boolean

`and`, `or`, and `not` are the boolean operators. `and` and `or` short-circuit.

### Assignment

`=` assigns. `:=` declares a mutable binding, `:` with `=` declares with an explicit type, and `::` declares a compile-time constant.

Compound assignment uses the corresponding binary operator and writes its result back to the target. The target must be writable and the result must fit its type. Remainder, bitwise operations, and shifts take integer operands. Pointer targets also support `+=` and `-=` with an integer offset in elements.

The compiler finds the target and reads its previous value before evaluating the right-hand side. In `values[next_index()] += delta()`, each function is called once, in that order. Assignment expressions return the stored value and group from right to left.

### Cast and Access

`as` casts between scalars and reads a union payload. `.` is member access with automatic deep pointer dereference. `&x` takes an address, `*p` dereferences, and `p[i]` indexes a pointer or array.

## 4. Literals

```abyss
decimal := 42
grouped := 1_000_000
hex := 0xFF_00
binary := 0b1010_0110
octal := 0o755

ratio := 1.5
exponent := 2.5e10
whole := 3.0

flag := true
letter := 'A'
text := "a string"
c_text := c"a C string"
raw := `raw
multi-line`
```

| Literal | Type | Notes |
| :--- | :--- | :--- |
| Decimal, `0x`, `0b`, `0o` | untyped int | `_` separators allowed. Parsed to 32 bits. |
| Float, exponent | untyped float | `1.5`, `1e6`, `2.5e-4`. |
| `true`, `false` | `bool` | |
| `'A'` | untyped int | There is no `char` type. |
| `"..."` | `Str` | Escapes decoded by the target. |
| `` `...` `` | `Str` | Raw multi-line; no escape processing. |
| `c"..."` | `&u8` | Null-terminated C string. |
| `.{ name: val }` | struct | Contextual struct literal. |
| `.(v1, v2)`, `.()` | tuple | Structural or contextual nominal tuple literal. |
| `.[v1, v2]` | array | Contextual fixed-size array literal. |

Prefix a literal with its type to construct it explicitly, as in `Point.{ x: 1, y: 2 }`, `Pair.(1, "one")` and `[2]u8.[1, 2]`. A leading `.member` uses the expected type for static member lookup. See [Contextual Dots](../03-the-guide/04-structs-and-types.md#contextual-dots).

A null pointer has no literal. The generic prelude function `null()` uses the surrounding pointer type, as in `ptr: &u8 = null()`.

Integer literals accept magnitudes through `18446744073709551615` in every supported base. Larger magnitudes produce a diagnostic even in a 128-bit context. Use an explicit cast for deliberate narrowing.

```abyss
limit: u64 = 10_000_000_000
mask: u64 = 0xffff_ffff_0000_0000
```

String and character escapes cover `\n`, `\t`, `\r`, `\0`, `\\`, `\"`, and `\'`. `\xNN` and `\u{...}` are accepted by the lexer; native builds decode them, and the VM decodes the common set above.

## 5. Separators and Comments

Statements and list items are separated by newlines or commas. A comma groups names in a shared declaration and separates several statements on one line:

```abyss
add :: fn(a, b i32) i32 { a + b }

main :: fn() {
    print(1), print(2)
    values := .[
        10
        20
    ]
    print(values[1])
}
```

Semicolons are a syntax error everywhere. A trailing comma is allowed in a list or after a statement. Comments are single-line and begin with `--`; `//` and `/* */` are not Abyss syntax, and there are no doc-comment forms.

---

[Previous: System & Threading](06-sys-and-threading.md) | [Next: Pods & Testing →](08-pods-and-testing.md)
