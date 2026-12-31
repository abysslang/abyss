# Control Flow: Branching, Loops, and Matching

Abyss has three control-flow forms: `if`, `while`, and `for`, plus `match` for selecting an arm by value or union member. All of them are expressions, so they can produce values where a value is expected.

```abyss
Color :: enum { red, green, blue }

main :: fn() {
    i := 0
    while i < 3 {
        i = i + 1
        print(if i == 2 { "two" } else { "other" })
    }

    for n in range(0, 3) {
        print(n)
    }

    match Color.green {
        .red { print("red") }
        .green, .blue { print("cool") }
    }
}
```

---

## 1. `if` and `else`

An `if` condition does not need parentheses. Its body always requires braces, which cleanly separates the condition from the body with zero whitespace rules. An `else` branch has no header condition and accepts a single expression, an `else if`, or a braced block:

```abyss
status :: fn(ready bool) Str {
    if ready { "ok" } else "not ready"
}
```

Parentheses group expressions normally. An `else` belongs to the nearest open `if`, `while`, or `for`. Because every `if`, `while`, and `for` body is braced, nesting is unambiguous:

```abyss
report :: fn(ready, detailed bool) {
    if ready { if detailed { print("ready") } } else print("waiting")
}
```

Branches can mix blocks and single expressions:

```abyss
main :: fn() {
    temperature := 85
    if temperature > 100 {
        print("boiling")
    } else if temperature > 60 {
        print("warm")
    } else {
        print("cool")
    }
}
```

### Using `if` as an Expression

When an `if` produces a value, both branches must have compatible types:

```abyss
main :: fn() {
    threshold := 10
    priority := if threshold > 5 { "high" } else { "normal" }
    print(priority)
}
```

An `if` without an `else` produces the unit value. A branch that exits through `ret`, `break`, or `cont` does not supply a result.

### Block Conditions

A condition may be a block. Its last expression is the boolean test, and the block runs before the branch:

```abyss
main :: fn() {
    probe := 42
    threshold := 10
    if {
        reading := probe
        reading > threshold
    } {
        print("over threshold")
    }
}
```

## 2. `while` Loops

```abyss
main :: fn() {
    i := 0
    while i < 5 {
        print(i)
        i = i + 1
    }
}
```

The condition can be a block, which lets a loop compute its test before deciding whether to continue:

```abyss
main :: fn() {
    checked := 0
    limit := 3

    while {
        checked = checked + 1
        checked < limit
    } {
        print(checked)
    }
}
```

### `break` and `cont`

`break` exits the nearest loop, and `cont` starts its next iteration. Both work inside a block condition as well, where they apply to the loop being tested:

```abyss
main :: fn() {
    n := 0
    while n < 10 {
        n = n + 1
        if n % 2 == 0 { cont }
        if n > 7 { break }
        print(n)
    }
}
```

Use `cont` to skip to the next iteration.

### Loop Results and `else`

Like `if`, both `while` and `for` require braces for their body, while the optional `else` branch accepts a single expression or a braced block. The body result is discarded. When the condition becomes false or iteration is exhausted, the loop evaluates `else`, even if the body never ran. The last expression of that branch supplies the loop result. A `break value` supplies the result immediately and skips `else`.

```abyss
first_even :: fn(values []i32) i32 {
    for value in values {
        if value % 2 == 0 { break value }
    } else -1
}

answer :: fn() i32 {
    while true { break 42 }
}
```

All paths that leave the loop with a result must agree on the type. A bare `break` supplies unit. Natural completion without an `else` also supplies unit, so a loop that might finish normally needs an `else` to return a value. A literal `while true` can return a value through `break` alone. The loop's own `else` is outside that loop: its `break` or `cont` refers to an enclosing loop, if one exists. Iteration bindings are visible only in the body.

## 3. `for` Loops

`for` iterates any value that provides a `next()` method or an `iter()` method. Arrays, slices, integer ranges, and the standard collections all work:

```abyss
main :: fn() {
    values: [3]i32 = .[10, 20, 30]
    for value in values {
        print(value)
    }

    for n in range(0, 4) {
        print(n)
    }

    names := List(Str).new(alloc.os_handle())
    names.push("alice")
    names.push("bob")
    for name in names {
        print(name)
    }
    names.destroy()
}
```

### Iteration Protocol

`for value in source` adapts the source through `core.iter` once. It borrows the
source and uses its `next() -> Maybe(T)` method if it is already an iterator.
A nominal collection can instead provide an `iter()` method that returns an
iterator:

```abyss
Countdown :: struct {
    current i32

    next :: fn(self &Self) Maybe(i32) {
        if self.current == 0 { ret Maybe(i32).none() }
        value := self.current
        self.current = self.current - 1
        Maybe(i32).some(value)
    }
}

main :: fn() {
    counter: Countdown = .{ current: 3 }
    for value in counter {
        print(value)
    }
}
```

Arrays also work directly in `for`. To construct an array iterator explicitly,
use the prelude functions `iter(&array)` and `iter_ref(&array)`:

```abyss
main :: fn() {
    values: [3]i32 = .[7, 8, 9]

    for value in iter(&values) {
        print(value)
    }

    for pointer in iter_ref(&values) {
        *pointer = *pointer * 2
    }
}
```

Iterating `&value` calls the prelude function `iter_ref` instead of `iter`.
For arrays this yields pointers to their elements. For nominal collections it
delegates to their `iter_ref()` method:

```abyss
main :: fn() {
    values: [3]i32 = .[7, 8, 9]
    for pointer in &values {
        *pointer = *pointer + 1
    }
    print(values[0] + values[1] + values[2])
}
```

### Several Iterators at Once

One `for` can drive several iterators. Each binding pattern pairs with one source, and the counts must match:

```abyss
main :: fn() {
    for a, b in range(0, 3), range(10, 13) {
        print(a + b)
    }
}
```

The loop ends when any iterator is exhausted. It does not rely on `len()`; the iterator protocol decides when iteration is complete. `range(first, end)` takes its element type from `first`, includes `first`, and excludes `end`. Equal or reversed bounds yield no values. `Range.new` remains available for `i32` bounds.

Use `count()` with another iterator for a zero-based `u64` index. Use `count_as(T)` to choose a different integer type. Counters do not exhaust and wrap at their type's limit, so pair them with a finite source or use `break`.

A loop can use any [destructuring pattern](04-structs-and-types.md#destructuring). Each pattern consumes one iterator, regardless of how many names it introduces. The names are local to the loop body.

```abyss
main :: fn() {
    entries := .[.("first", 42), .("second", 99)]
    for index, .(name, _) in count(), entries {
        print(index)
        print(name)
    }
}
```

An explicit qualifier checks the item type. Here the first iterator yields records and the second yields arrays.

```abyss
Row :: struct { name Str }

main :: fn() {
    rows: [2]Row = .[.{ name: "a" }, .{ name: "b" }]
    for Row.{ name }, .[left, right] in rows, .[.[1, 2], .[3, 4]] {
        print(name)
        print(left + right)
    }
}
```

## 4. `match`

`match` evaluates its subject once. It tries alternatives in source order and runs only the first matching arm. Separate alternatives with commas or newlines.

Use braces to separate each pattern from its body. The final `else` accepts a single expression or a braced block, just like `if`. Write `else 0` for a single value or use a block for several statements. A `match` can have at most one `else`.

### Matching Enums

A leading dot uses the subject’s type. Write `.red` or `Color.red`. A bare `red` is an ordinary name and cannot stand for an enum variant, even when a local variable has that name.

```abyss
Color :: enum { red, green, blue }

describe :: fn(color Color) Str {
    match color {
        .red { "red" }
        .green, .blue { "cool" }
    }
}

main :: fn() {
    print(describe(Color.red))
    print(describe(Color.blue))
}
```

The same variants can be written with an explicit type.

```abyss
Color :: enum { red, green, blue }

label :: fn(color Color) Str {
    match color {
        Color.red { "stop" }
        Color.green, Color.blue { "go" }
    }
}

main :: fn() {
    print(label(Color.green))
}
```

Every variant must be covered, or the match needs an `else` arm:

```abyss
Color :: enum { red, green, blue }

label :: fn(color Color) Str {
    match color {
        .red { "stop" }
        else "go"
    }
}

main :: fn() {
    print(label(Color.blue))
}
```

### Matching Tagged Unions

Union patterns are types. The arm body runs when the value currently holds that member:

```abyss
area :: fn(shape i32 | f64) f64 {
    match shape {
        i32 { 0.0 }
        f64 { 1.0 }
    }
}

main :: fn() {
    print(area(7))
    print(area(1.5))
}
```

Use `match name in value` to bind the payload to `name`. The pattern determines the binding's type, so no cast is needed:

```abyss
describe :: fn(value i32 | bool) Str {
    match payload in value {
        i32 { "an integer" }
        bool { "a boolean" }
    }
}

main :: fn() {
    print(describe(7))
    print(describe(true))
}
```

A union arm with a binding accepts one member type. In the `else` arm a single name holds the original union.

You can also destructure the payload. Each explicit arm gets fresh names and checks the pattern against its own payload type. A composite pattern introduces no names in `else`. A dotted expression inside the arm list is still a value to compare.

```abyss
Pair :: struct(i32, i32)

sum :: fn(value Pair | bool) i32 {
    match .(a, b) in value {
        Pair { a + b }
        else 0
    }
}

main :: fn() {
    print(sum(Pair.(4, 5)))
    print(sum(false))
}
```

```abyss
kind :: fn(value i32 | bool | Str) Str {
    match payload in value {
        i32 { "number" }
        else { "text or flag" }
    }
}

main :: fn() {
    print(kind(1))
    print(kind("s"))
}
```

### Matching Other Values

Both `true` and `false` cover a `bool`. All other value domains require `else`, even when the subject is a constant. Character literals take the integer type of the subject. For structs, nominal types, tuples, arrays, and `Str`, `match` compares values through `core.eq(&a, &b)`, which calls `T.eq(other)` when defined and otherwise compares fields, elements, or union tags and payloads structurally at compile time.

```abyss
grade :: fn(c u8) Str {
    match c {
        'A', 'a' { "excellent" }
        'B' { "good" }
        else .empty()
    }
}

toggle :: fn(flag bool) bool {
    match flag {
        true { false }
        false { true }
    }
}

main :: fn() {
    print(grade('A'))
    print(toggle(false))
}
```

An ordinary value pattern is an expression checked against the subject type. Expressions after a successful alternative are skipped. `match x in value` makes the evaluated subject available as `x` inside each arm. Only union patterns narrow the binding.

`Str` compares bytes, including embedded zero bytes. Pointers compare addresses. Arrays compare elements in order. Records and tuples compare corresponding fields, ignoring padding. A nested union compares the tag and the active payload. A top-level union always matches by member type.

### Match Result Types

The expected result type flows into each arm, independently of the subject type. Without an expected type the arms must infer a common result. For enums, unions and booleans, omitting a case without `else` yields this diagnostic.

```
  ● type · main.a:4:12
  │ non-exhaustive match; add the missing cases or else
```

## 5. Unwrapping with `or`

When `or` has a `bool` on the left, it performs short-circuit logical OR. When the left side is a tagged union or a type implementing the `core.or_step` protocol (`as_union()` or `is_some()`/`unwrap()` — including `Maybe(T)`), `or` evaluates the left side **once**, returns the unwrapped value on success, or evaluates the right-hand expression on failure.

Braces are optional on the right side, just like `else`, and diverging expressions (`ret`, `break`, `cont`) work naturally:

```abyss
parse_or_default :: fn(res u32 | InputError) u32 {
    res or 8080
}

double_or_exit :: fn(opt Maybe(i32)) i32 {
    val := opt or ret -1
    val * 2
}
```

The compiler selects the union member bidirectionally with no left-vs-right bias:

- **From context:** `a: u32 = res or { ret }` or `fn() u32 { res or 80 }`
- **From the fallback type:** `a := res or 42 as u32`, `a := res or 42` (when only one integer member exists), or `a := res or .{ x: 1, y: 2 }`
- **Explicitly with `as`:** `a := res as u32 or { ret }` (without trapping on mismatch; bare `opt as T` outside `or` remains disallowed)

For `Maybe(bool)`, `or` uses unwrap semantics (`Maybe(bool).some(false) or true` yields `false`). When a union has multiple matching candidates or no target type can be inferred (e.g., `a := raw_union or { ret }`), the compiler reports an error rather than guessing. Use `match` whenever you need to inspect the error value itself.

Custom wrapper types opt in without compiler special cases by defining `as_union(self &Self)` (unwrapped recursively through `core.or_step`, up to depth 16) or `is_some(self &Self) bool` and `unwrap(self &Self) T`.

## 6. Early Return

`ret` leaves the enclosing function immediately. With a value it returns that value; bare `ret` returns nothing:

```abyss
find_first_negative :: fn(values []i32) Maybe(i32) {
    for value in values {
        if value < 0 { ret Maybe(i32).some(value) }
    }
    Maybe(i32).none()
}

dump :: fn(label Str) {
    if label.len == 0 { ret }
    print(label)
}

main :: fn() {
    values: [3]i32 = .[4, -2, 9]
    print(find_first_negative(Slice(i32).new(&values[0], 3)).unwrap())
    dump("")
    dump("done")
}
```

## 7. Deferred Cleanup (`defer`)

`defer expr` schedules an expression to run when the enclosing block or branch exits — whether by reaching `}`, `ret`, `break`, or `cont`. Multiple defers in the same scope execute in LIFO (last-in, first-out) order:

```abyss
sum_temp :: fn(flag bool) i32 {
    tmp := List(i32).new(alloc.os_handle())
    defer tmp.destroy()
    tmp.push(3)
    tmp.push(4)
    if flag { ret tmp.get(0) + tmp.get(1) }
    0
}
```

Key rules:

- **Block-scoped**: A `defer` inside an `if` branch, `match` arm, inner `{ ... }`, or loop body runs when that scope exits, not at the end of the function. Inside loops, `cont` and `break` unwind only the defers up to the loop boundary.
- **Value preservation**: A block's tail value, `ret value`, and `break value` are evaluated (and copied when returning an aggregate) before deferred expressions run.
- **Static scoping**: Names inside `defer` resolve where `defer` is written, so later shadowing does not change which binding runs. Mutations through live references remain visible when the deferred expression executes.
- **Single-check semantics**: The deferred expression has type `unit`, is parsed and type-checked once, and is pruned naturally when inside an eliminated `if cmpt` or `match` branch.
- **Control boundaries**: `defer` is not allowed at top-level file scope. `ret`, `break`, and `cont` cannot exit a `defer` body, though a nested `fn` or loop inside `defer` keeps its own scope.

### Typed iteration

Use `for cmpt i in count { ... }` for a compile-time integer count and a constant index. Each iteration has its own typed body. See [typed iteration](07-comptime-and-metaprogramming.md#2-typed-iteration) for examples and expansion limits.

## 8. Source Locations and Fatal Errors

`source_location()` is a compile-time `SourceLocation` with the current file, line, and one-based byte column:

```abyss
main :: fn() {
    location := source_location()
    print(location.file.ends_with(".a"))
    print(location.line)
    print(location.column)
}
```

Pass the location to the prelude function `fall` to report a runtime failure.

```abyss
check_depth :: fn(depth i32) {
    if depth < 0 { fall(source_location()) }
}

main :: fn() {
    check_depth(10)
    print("inside range")
}
```

`fall(location)` writes to standard error and exits with status 1. `fall_at(location)` performs the same abort when you already hold a `SourceLocation`.

## Idiomatic Summary

| Control Flow | Idiomatic Abyss | Avoid |
| :--- | :--- | :--- |
| **Choice as value** | `val := if cond { a } else { b }` | Predeclaring and assigning in branches |
| **Loop continuation** | `cont` | `continue` |
| **Iteration** | `for item in collection` | Manual index loops |
| **Matching** | `.variant`, union types, or values with exhaustive coverage | Bare enum variants or missing `else` on open domains |
| **Scope cleanup** | `defer res.destroy()` | Duplicating cleanup before every `ret`/`break` |
| **Catch-all arm** | `else value` or `else { ... }` | `_` or `default` |

---

[Previous: Basics](01-basics.md) | [Next: Functions & Methods →](03-functions-and-methods.md)
