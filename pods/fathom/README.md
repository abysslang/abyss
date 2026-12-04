# Fathom

Fathom checks selected proof obligations in Abyss programs. It embeds the Abyss frontend, so parsing and type checking produce the compiler's usual diagnostics. After type checking, Fathom walks typed HIR and uses the Z3 pod to look for inputs that violate each obligation. No compiler phase or syntax option is required.

```sh
./abyss b-fathom
./fathom path/to/source.a
./abyss test-fathom
```

Build from the Abyss checkout. The standalone checker needs Z3 on Linux. Set `FATHOM_Z3` to use a specific executable. The default solver budget is 3000 ms per query; change it with `--timeout-ms`. Like `abyssc`, Fathom needs the Abyss standard library when it opens a source file.

```abyss
quotient :: fn(numerator, divisor i32) i32 {
    --: requires divisor > 0
    result := numerator / divisor
    --: assert divisor != 0
    result
}

first_or_zero :: fn(values [4]i32, index i32) i32 {
    if index < 0 or index >= 4 { ret 0 }
    values[index]
}
```

Use `--: requires` at the beginning of a function body, before any assertions or statements. It constrains the function inputs; the checker rejects a group of requirements that admits no inputs. Use `--: assert` between block statements to prove a condition at that point. A condition is `true`, `false`, a Boolean name, or a comparison such as `index >= 0` or `left != right`. The comparison starts with an in-scope scalar name and takes a same-typed name, a Boolean literal, or an in-range decimal integer. The operators are `==`, `!=`, `<`, `<=`, `>`, and `>=` (only equality and inequality for Booleans).

Fathom automatically checks integer division and remainder for a zero divisor and signed minimum divided by −1. It also checks dynamic indexing of fixed arrays. It uses guards from conditional branches, early returns, and short-circuit Boolean expressions. Fixed-width arithmetic is modeled with bit vectors, including wrapping addition, subtraction, and multiplication. A counterexample gives the source location and concrete input assignments from Z3; the model prefixes parameter names with `arg_` and prints bit vectors in hexadecimal or binary.

This MVP checks top-level function bodies in the requested source file. It supports Boolean and 8-, 16-, 32-, and 64-bit integer inputs, fixed arrays of integers, initialized local bindings, and straight-line or conditional control flow. Calls, assignments, loops, pointers, slices, and other unmodeled operations encountered in checked bodies produce an unsupported diagnostic. Imports are type checked as needed but their bodies, top-level initializers, and caller obligations for `requires` are outside the proof scope. A passing report establishes the listed obligations under the supplied contracts; it does not establish general memory safety.

The library entry point is `fathom.verify(arena, path, source, executable, timeout_ms)` in `fathom.a`. It returns a report with counts and diagnostics allocated in the supplied arena. Frontend errors retain the compiler's fatal behavior. The command exits nonzero for failed, inconclusive, unsupported, or malformed obligations.
