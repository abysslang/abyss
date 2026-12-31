# Comptime & Metaprogramming

Metaprogramming in Abyss is ordinary Abyss code. The compiler folds simple `cmpt` expressions during type checking and interprets AIR for expressions that need execution. Use typed functions and `for cmpt` to specialize code. Strings always remain data.

```abyss
SUM_TO_100 :: cmpt {
    total := 0
    i := 1
    while i <= 100 {
        total = total + i
        i = i + 1
    }
    total
}

triple :: fn(x i32) i32 { x * 3 }

main :: fn() {
    print(SUM_TO_100)
    print(triple(5))
}
```

---

## 1. Compile-Time Evaluation with `cmpt`

`cmpt` forces its operand to be evaluated before code generation. It can decorate a constant, a block, a function call, or a single expression:

```abyss
FACTORIAL_10 :: cmpt {
    fact :: fn(n u64) u64 {
        if n <= 1 { 1 } else { n * fact(n - 1) }
    }
    fact(10)
}

main :: fn() {
    print(FACTORIAL_10)
}
```

The VM runs the block once, and the emitted code contains only the resulting literal. Loops, functions, and control flow are all available; anything the VM can compute is fair game.

`cmpt` also marks call sites, which is handy when an argument must be a value rather than a runtime expression:

```abyss
main :: fn() {
    print(cmpt 2 + 2)
}
```

### What Comptime Can and Cannot Do

Compile-time code runs in a sandbox separate from runtime state:

- Compile-time evaluation cannot read or write a mutable global (`mutable global cannot be accessed at compile time`).
- A mutable global's initializer must itself be a compile-time constant (`mutable global initializer must be a compile-time constant`).
- A pointer produced inside `cmpt` cannot be stored in runtime storage (`compile-time pointers cannot escape into runtime code`).

Arena allocation, loops, and reflection all work at compile time, which is what makes generated code practical.

## 2. Typed iteration

`for cmpt i in count` checks the body once per index. The index is an immutable `u64` that starts at zero and stops before `count`. The count must be a compile-time integer. Use `cmpt` around a function call if it needs the interpreter.

When the source is a struct or tuple type, bind a pair instead. Each visible field supplies an immutable `Str` name and a `type` in declaration order. Use `_` to discard either binding. A tuple uses names such as `_0` and `_1`.

```abyss
total :: fn(x T: type) u64 {
    sum := 0 as u64
    for cmpt .(name, ty) in T {
        part: ty = x[name]
        sum += part as u64
    }
    sum
}

main :: fn() {
    print(total(.{ left: 10 as u32, right: 12 as u64 }))
    print(total(.(12, 4, 17)))
}
```

Each iteration can use different field types and call different functions. Operations on `x` still run when `total` runs. The emitted code has no counter or back edge for this loop. With a zero count, the parser still checks syntax and the typer skips the body.

The construct has no `else`, `break` or `cont` target of its own. An ordinary loop inside it can still use loop control. A `ret` exits the surrounding function. Expansion is limited to 65,536 iterations and a shared budget of 1,048,576 typed nodes per compilation. Prefer ordinary `for` when each element needs the same operations.

## 3. Field selection and result types

`record["name"]` selects a field just like `record.name`. The same key on a type, `Record["name"]`, selects the field type. `Record[0]` selects the type of the first visible field. A computed key must be a constant `Str`. Visibility and assignment rules still apply. The previous `#` source injection syntax has been removed. Use functions returning `type` for type construction and generic functions for behavior. There is no operation to turn a string into a declaration.

A helper with generic or `cmpt` parameters can use `_` as its result type when a specialized tail expression determines the type. The typer binds the arguments and discards inactive branches before inferring the result.

```abyss
choose :: fn(x T: type, cmpt flag bool) _ {
    if flag { x } else { false }
}

main :: fn() {
    print(choose(43, true))
    print(choose(43, false))
}
```

Prefer an explicit return type for recursive functions and stable public interfaces.

## 4. Reflection

`info(T)` returns a `&TypeInfo()` describing a type, available at compile time and at runtime:

```abyss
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
        result       &TypeInfo()
        is_extern    bool
        has_private_fields bool
    }
}
```

Read it directly for a concrete type. Inside `cmpt`, it produces values you can compute with:

```abyss
Record :: struct {
    pair   (i32, bool)
    values [3]u16
}

main :: fn() {
    print(info(Record).name)
    print(info(Record).field_count)
    print(cmpt info(Record).fields[0].name)
}
```

Treat the descriptor graph as read-only. Requests for the same type from the same file can share storage, including references inside recursive types. Use `id` for identity within a compilation.

- `name` is the canonical type name; `kind` is a `TypeKind` such as `struct_`, `enum_`, `union_`, `ptr`, or `func`.
- `fields` and `field_count` list fields or enum variants; each `FieldInfo` has `name`, `type_info`, and a `value` for enum members.
- `element` and `length` describe arrays and pointers; `members` and `member_count` list tagged-union alternatives.
- `params`, `param_count`, `result`, and `is_extern` describe function types.

`info` accepts a type or an expression. In `info(make_record()).type` the call to `make_record` is type-checked and never executed. A constant alias such as `record :: info(Record)` also exposes `record.type`. A runtime descriptor only stores data. Its `id` is meaningful within the current compilation.

Use direct projections for a single property. They can avoid emitting the record graph.

```abyss
User :: struct {
    id      u64
    address struct { city Str }
}

main :: fn() {
    print(info(&[2]i32).name)
    print(info(User["id"]).name)
    print(info(compiler.element_type([4]u16)).name)
    print(info(User).size)
}
```

| Expression | Result |
| :--- | :--- |
| `info(T).name` | Canonical name of `T` as `Str`. |
| `typeof(expr)` | The static type of `expr`. |
| `info(T).size` | Size of `T` in bytes (`u64`). |
| `S[name]` | Field type of a struct or tuple by compile-time `Str` or integer index. |
| `compiler.element_type(X)` | Element type of `[N]T` or `&T`. |
| `compiler.type_from_id(n)` | The type with compile-time id `n`. |
| `compiler.member(T, "name")` | Associated constant or method on `T` (shares dot-lookup and visibility rules). |
| `compiler.static_ref(value)` | Pointer to a static global initialized once before `main()`. |
| `compiler.struct_type(fields[, Template])` | Build a struct from `[N]`/`Slice` of `StructField` or generate forwarding methods from `compiler.Forward(M)` onto a nominal template. |

### Working with a descriptor

The methods live in [core/reflection](../../pods/core/reflection.a). Use `iter()` for a uniform sequence of field descriptors and `field(name)` to look one up by a runtime string. The latter returns `Maybe(&FieldInfo())`. Numeric predicates inspect the kind. The atomicity check walks nested fields conservatively, including the case where private fields are hidden.

```abyss
Point :: struct { x i32, y i32 }

main :: fn() {
    d := info(Point)
    for field in d.iter() {
        printf("{} {}\n", .(field.name, field.type_info.name))
    }
    print(d.field("x").unwrap().type_info.is_integer())
    print(d.is_atomic())
}
```

### Formatting by Reflection

Use `print(value)` for ordinary formatting. A suitable `display` method wins, and structural formatting visits fields with typed projections. The `{:?}` format specifier requests structural output even when a type has a display method. Only explicit runtime uses of `info` need reflection data in the executable.

## 5. Compile-time failures and source locations

`compile_error("message")` rejects a reachable specialization at compile time. It accepts a compile-time `Str`. For a runtime failure, pass `source_location()` to `fall` at the site you want reported.

```abyss
check :: fn(ok bool, where SourceLocation) {
    if not ok { fall(where) }
}

main :: fn() {
    check(true, source_location())
}
```

The location contains `file`, `line` and `column`. Lines and byte columns start at one. A helper that calls `source_location()` itself reports its own location.

---

[Previous: Generics & Types](06-generics-and-types.md) | [Next: Modules & Imports →](08-modules-and-imports.md)
