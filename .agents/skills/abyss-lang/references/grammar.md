# Abyss Grammar & Syntax Specification

This reference details the grammar, tokenization, type system, and AST/HIR rules of the Abyss programming language.

---

## 1. Keywords & Tokens

### Keywords
`fn`, `struct`, `enum`, `union`, `as`, `if`, `else`, `while`, `for`, `in`, `match`, `ret`, `defer`, `break`, `cont`, `cmpt`, `Self`, `true`, `false`.

`defer expr` schedules `expr` to run when its enclosing block or branch exits (normal end, `ret`, `break`, or `cont`) in LIFO order. `defer` has type `unit`, is disallowed at top-level file scope, and forbids `ret`, `break`, or `cont` exiting the deferred body (nested functions and loops inside `defer` keep their own scopes). Block return values and `ret`/`break` values are evaluated before deferred expressions run.

After an `if` or `while` condition, or the source list of a `for`, parse one body expression. A braced body ends at its closing brace. The iterator count is set by the number of `for` bindings. An optional `else` takes another body expression and attaches to the nearest open control expression. A `break` may take a value on the same line, like `ret`. The parser links breaks to their own loop, including breaks in a `while` condition. A nested function starts a fresh loop scope.

`null()` calls a generic function from the core prelude. A surrounding pointer type supplies the pointee type.

### Operators & Delimiters
- Comments: `--` (single-line only, up to the end of the line)
- Bindings: `:=` (mutable declaration), `::` (compile-time binding / function definition)
- Assignment: `=`, `+=`, `-=`, `*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=`. These group from right to left and return the stored value. Compound assignment resolves the target and loads its old value once before evaluating the right-hand side.
- Arithmetic: `+`, `-`, `*`, `/`, `%`
- Comparison: `==`, `!=`, `<`, `<=`, `>`, `>=`
- Logical: `and`, `or`, `not`
- Access: `.` (member access with automatic deep pointer dereferencing), `:` (type annotation), `::` (comptime / namespace)
- Sequencing: `,` (separates multiple expressions/statements on a single line, e.g. `{ a := 1, a + 2 }`; completely optional whenever breaking to a new line)
- The core compiler module provides ordinary call bindings. Use constant aliases to preserve the call site.
  - `source_location()`: Returns a compile-time `SourceLocation` containing the source path and 1-based line and byte column. Pass the value to `fall` to report a runtime failure.
  - `info(T).size`: Evaluates memory size of type `T` in bytes as `u64`. Sizes of types imported from C headers are resolved by the hosted native toolchain.
  - `compiler.c_value("header.h", "NAME", T)`: Reads an integer value declared by a target C header. The header and C identifier are string literals; `T` is a fixed-width integer type.
  - `typeof(x)`: Evaluates the static type of expression `x`.
  - `is(val, Type)`: Tests if tagged union `val` currently holds variant `Type` (returns `bool`).
  - `tag(val)`: Returns the numeric discriminant tag of tagged union `val` (`u32`).
  - `info(x).type` yields the reflected type for a value or type. `info(T).length` gives the fixed array length and zero for other types.
  - `info(T).name`: Returns the canonical name of type `T` as a compile-time `Str` literal.
  - `info(T)`: Returns `&TypeInfo()` at compile time or runtime. At runtime, call `info` directly to get metadata owned by the program; a pointer produced by an explicit `cmpt` expression cannot escape into runtime code. `print(info(T))`, `fmt`, and `String.of` show the type name and shape. References to other types are displayed by name, so recursive types format without following cycles.
  - `compiler.type_from_id(id)`: Reconstructs a `type` from a compile-time integer type ID.
  - `compiler.member(T, "name")`: Resolves an associated constant or method on `T` using normal dot-lookup and visibility rules.
  - `compiler.static_ref(value)`: Returns `&T` to a unique static global initialized once before `main()`.
  - `compiler.struct_type(fields[, Template])`: Synthesizes a struct from `[N]` or `Slice` of `StructField`, or generates real forwarding methods from `compiler.Forward(M)` onto an optional nominal template.
  - `compiler.element_type(ArrayOrPtr)`: Extracts the underlying element type from an array `[N]T` or pointer `&T`.
  - `StructOrTuple[name_or_index]`: Selects a struct or tuple field by a compile-time `Str` name or integer index.
- Comptime keyword: `cmpt` (forces compile-time constant evaluation for expressions, variables, or function parameters)

---

## 2. Modules

`import(path)` is a prelude call that takes a compile-time `Str`. It
returns a nominal namespace struct value. Every top-level declaration can be
accessed with normal member syntax. Prelude names are available for unqualified
lookup but are not exported automatically.

A leading `./` or `../` resolves relative to the importing file. Other paths are
resolved from the working directory, with support for `--map` and `-I`. An
extensionless path first tries `name.a`, then `name/name.a`; each candidate also
supports platform-specific source variants. An explicit `.a` selects a file.

A resolved file has one module identity per compilation. Pass a namespace as a
runtime value or use its type through `typeof(import(path))`. Circular module
references are allowed, but circular value initialization is rejected.

## 3. Types

For hosted native code, use `extern ["header.h"] "symbol" &fn(...) T` to use the C declaration in the header. Omit `"symbol"` to use the Abyss binding name. Use `extern ["header.h"] "CType" struct { ... }` for a named native type. Its fields, if listed, keep their C names, and its layout comes from the header.

### Primitive Types
- Unsigned integers: `u8`, `u16`, `u32`, `u64`
- Signed integers: `i8`, `i16`, `i32`, `i64`
- Floating-point: `f32`, `f64`
- Boolean: `bool`
- Empty tuple: `()` (literal `.()`, single-element `(T,)`; omit return type on functions that return no value)
- Untyped constants: untyped int, untyped float, untyped str (coerced during type checking).
  - *Note on characters:* Abyss has **no** `char` primitive type. Character literals like `'x'` are compile-time `untyped int` and coerce to any integer or float.

### Compound Types
- **Pointers**: `&T` (raw memory reference)
- **Signature captures**: `fn(a, b T: type) T` captures `T` from the arguments, `[N: u64]T: type` extracts an array length and element type, and `Buffer(T: type, N: u64)` matches nominal specialization arguments. A result pattern such as `&T: type` can use the expected result type. Declare each capture once, then reuse its name without `:`.
- **Function pointers**: `&fn(A, B) C`; the parameter list contains types only. Omit the result for a function that returns no value. `fn(a A, b B) C { ... }` defines a value, using names and a body. The result starts on the same line as the closing parenthesis.
- **Fixed Arrays**: `[N]T` (e.g. `[4]i32`, initialized with `.[1, 2, 3, 4]`)
- **Slices**: `[]T` or `Slice(T)`
- **Tuples**: `(T1, T2)` is structural and `struct(T1, T2)` declares a nominal tuple (works in bindings and type functions). Use `.(v1, v2)` or `.()` for values and `.0`, `.1` for projection. Local patterns use `.(a, .(_, c)) := value`. `(T,)` is a single element type; `(T)` is grouping; `struct(T)` needs no trailing comma.
- **Structs**: `struct { field1 T1, field2 T2 }` (NO colons in field definitions; grouped fields `x, y i32` supported; initialized with `.{ name: val }`)
- **Enums**: `enum [ReprType] { A, B, C }`
- **Tagged Unions (Sum Types)**: `T1 | T2` (checked via `is(val, T)`, downcast via `val as T`, tag via `tag(val)`)
- **Type Functions (Generics)**: `fn(T type) type { struct { ... } }` or `fn(T type) type { struct(T, ...) }` (instantiated via `TypeFn(T)`)

---

## 4. Struct & Namespace Semantics

Structs serve both as data containers and as orthogonal namespaces:

```abyss
-- Data Struct
Vector2 :: struct {
    x f32
    y f32

    new :: fn(x f32, y f32) Self {
        .{ x: x, y: y }
    }

    add :: fn(self &Self, other &Vector2) Vector2 {
        .{ x: self.x + other.x, y: self.y + other.y }
    }
}

-- Namespace Struct (Zero Fields)
Math :: struct {
    PI :: 3.141592653589793

    abs :: fn(x f32) f32 {
        if x < 0.0 { -x } else { x }
    }
}
```

- A module namespace provides its top-level declarations as static members.
- Method calls `val.method(args)` are syntactic sugar for `Type.method(&val, args)` when the first parameter is `self &Self`.

---

## 5. Contextual Dots and Match Expressions

A leading `.name` uses the expected type as the receiver for ordinary static member lookup. Calls, generics and `cmpt` follow the same type rules. Type-qualified literal forms include `Person.{ name: "John" }`, `Pair.(1, .empty())` and `[2]Mode.[.on, .off]`. Without a qualifier, the expected type supplies field and element types. Without either, literals infer structural types and member names need a qualifier. Write `if ready { .(1, 2) } else .(3, 4)` for a branch yielding a tuple.

A literal suffix applies to the whole array type. For example, `[2]&Mode.[&a, &b]` means `([2]&Mode).[&a, &b]`. The element type may include qualified names, calls, pointers, unions, function signatures or nested arrays. Delimited expressions inside that type can contain their own literals.

### Binding and assignment patterns

`pattern := value` introduces names and `pattern = value` assigns to existing places. Composite patterns use the same dot as constructors, with an optional type qualifier. Tuple and fixed array patterns cover every position. Struct patterns select fields by name. A subpattern can itself be qualified, as in `.(Pair.(a, b), .{ name }, .[x, _])`. A named field can lead into another composite pattern via `.{ point: .(x, y) }`. Field aliases are invalid. Single names cannot repeat. The discard `_` can repeat.

Ordinary parentheses group expressions or construct tuple types. Tuple literals and tuple patterns always require the dot, including nested tuples. Use `.(a, b) = .(b, a)` to swap values. A tuple-valued expression such as `pair`, `(pair)` or `get_pair()` can supply the source directly. Assignment evaluates target addresses left to right, evaluates the source once and writes in order.

`for cmpt .(name, ty) in T { body }` binds each visible field of a struct or tuple type as a constant name and type. Either name may be `_`. `for cmpt i in count { body }` requires a single name and a compile-time integer bound. The index is a constant `u64` within each specialized body. A record subscript may be a constant `Str` naming a field. In a generic result position, `_` requests inference from the specialized tail expression.

`for pattern in source` binds each item. `match pattern in subject` checks a composite binder separately in every explicit arm, after payload narrowing. Composite names stay out of `else`. A single identifier still binds the entire subject there.

### Value matching

The subject of `match` is evaluated once. Alternatives run left to right until the first success. Braces separate each pattern list from its body. A single `else` may appear last with one expression or a braced block. Cover both boolean values to omit `else` for `bool`. Value patterns on other open domains require `else`. Strings compare by contents, pointers by address, and arrays and records by elements or fields.

```abyss
match byte {
    'A', 'a' { handle_a() }
    else handle_other()
}
```

### 1. Enum Matching
- Write `.red` or `Color.red`. A bare `red` cannot denote an enum variant.
- Multiple variants can be grouped in a single arm with commas `,`.
- Must be exhaustive (cover all variants or provide an `else` arm).

```abyss
Color :: enum { red, green, blue }

match c {
    .red { 10 }
    .green, .blue { 20 }
}
```

### 2. Tagged Union Matching with Binding (`match x in y`)
- Binds `x` to the inner payload value narrowed to the matched type within the arm:

```abyss
match val in u {
    i32  { print_i32(val) }
    bool { print_bool(val) }
}
```
*Note: Binding cannot be used in arms with multiple comma-separated types.*

### 3. Tagged Union Matching without Binding
- Groups multiple types together or uses `else`:

```abyss
match u {
    i32, f32 { handle_number() }
    else     { handle_other() }
}
```

### 4. Syntax Rules:
- Arm bodies use `{ ... }` blocks (never `=>`).
- Separated by newlines or commas (never semicolons `;`).
- At most one `else` arm is allowed and it must come last.
