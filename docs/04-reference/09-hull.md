# Proving with Hull

Use Hull to prove equalities and check a proof against a fixed specification.

Save this proof as `identity.hull`.

```hull
x: A
theorem self : x = x by refl(x)
```

Run the [standalone checker](../../pods/hull/README.md#quick-start) with `hull` on your path.

```sh
hull check identity.hull
```

Hull reports `proved self`. The statement `x = x` is a boolean term. The expression `refl(x)` constructs a theorem proving it. The checker compares the theorem's conclusion with the statement and rejects any remaining assumptions.

## Give the proof author a fixed goal

When another person or an agent writes a proof, keep the requirements in a separate file. Save these declarations and goals as `chain-spec.hull`.

```hull
x: A
y: A
f: A -> B
g: B -> C

goal reduce : lam(x, f(x))(y) = f(y)
goal align : g(lam(x, f(x))(y)) = lam(x, g(f(x)))(y)
```

`A`, `B` and `C` are type variables. The function `f` takes an `A` and returns a `B`. The term `lam(x, f(x))` binds `x` in `f(x)`. Applying it to `y` and substituting for `x` gives `f(y)`. The rule `beta` proves that single reduction.

List the obligations before writing a proof.

```sh
hull goals chain-spec.hull --json
```

Both entries have `proved: false`. The command successfully read the goals. They are still open.

## Reuse a proof inside another proof

Save the following as `chain-proof.hull`.

```hull
atY := fn(body) beta(lam(x, body)(y))
under := fn(h) fn(p) comb(refl(h), p)

prove reduce by atY(f(x))

left := under(g)(reduce)
right := atY(g(f(x)))
prove align by trans(left, sym(right))
```

`fn` creates a script function that captures names from its surroundings. Here `atY` captures `x` and `y`. The expression `under(g)` returns a function that lifts an equality through `g`. Once `reduce` succeeds, its name refers to the resulting theorem.

| Step | Equality proved |
| --- | --- |
| `left` | `g(lam(x, f(x))(y)) = g(f(y))` |
| `right` | `lam(x, g(f(x)))(y) = g(f(y))` |
| `sym(right)` | `g(f(y)) = lam(x, g(f(x)))(y)` |

The right side of `left` now matches the left side of `sym(right)`. The rule `trans` joins them to prove `align`.

```sh
hull verify chain-spec.hull chain-proof.hull --json
```

Successful verification returns exit status zero, `mode: "verify"`, `ok: true` and `proved: true` for both named goals.

## Diagnose the first failed step

Try replacing `trans(left, sym(right))` with `trans(left, right)` and run the same command. Hull reports `H302` at `trans` in the proof of `align`. The `expected` field shows the shared term `g(f(y))` with type annotations. The `actual` field shows the lambda application at the start of `right`. Reverse that proof with `sym` and verify again.

While working, use `prove align by ?` to see the goal and a hint. Every hole fails with `H400`. Use the original specification for editable expressions because the JSON target includes type annotations for display.

## Discharge temporary assumptions

Save this independent example as `symmetry.hull`.

```hull
p: bool
q: bool
flip := fn(a, b) sym(assume(b = a))
theorem exchange : (p = q) = (q = p) by deduct(flip(p, q), flip(q, p))
```

```sh
hull check symmetry.hull
```

`flip(p, q)` proves `p = q` under the assumption `q = p`. The second call proves the converse. The rule `deduct` removes each conclusion from the opposite proof's assumptions. This leaves a theorem with no hypotheses. Using `assume(x = x)` alone in the first example would leave an open assumption and fail with `H401`.

## What verification establishes

Hull evaluates proof functions in a separate process. Their work adds no runtime cost to an Abyss program. Each run starts with a fresh kernel. It accepts a theorem only when all assumptions have been discharged and the conclusion matches the goal up to renaming bound variables.

`check` verifies statements in the author's own file. For an independent result, pin the checker and specification separately, run `verify` and confirm every expected goal. Choosing the name `Byte` for a type variable supplies no arithmetic or memory semantics. Hull currently has no connection between a logical term and the instructions in an executable.

See the [Hull reference](../../pods/hull/README.md#rules) for the full rule list, file limits and diagnostic fields.

---

[← Previous: Pods & Testing](08-pods-and-testing.md) | [Back to Table of Contents →](../README.md)
