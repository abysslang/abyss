# Hull

Hull checks proofs in a small higher-order logic. The language can express typed lambda terms, equality, functions that construct proofs and named theorems. All derivations go through the [HOL Light kernel port](hull.a). This stage has no machine model, binary decoder or Abyss program verifier.

## Quick start

From the repository root, run

```sh
./abyss b-hull
./hull rules
./hull check pods/hull/examples/identity.hull
./hull goals pods/hull/examples/spec.hull --json
./hull verify pods/hull/examples/spec.hull pods/hull/examples/proof.hull --json
```

`./abyss hull` also builds and runs the tool. Use the driver or Sonar's GCC build for C output. The TinyCC fallback in this repository narrows the kernel's 128-bit handles.

## Keep the goal independent

`check` checks a complete file containing its own theorem statements. Editing both sides of that file can change what has been proved. For automated verification, keep the specification under the verifier's control and give the proof author write access only to the proof file. Pin the checker binary separately.

The [specification](examples/spec.hull) declares typed variables and named goals.

```text
x: A
y: A
f: A -> B

goal identity : lam(x, x)(y) = y
goal mapped : f(lam(x, x)(y)) = f(y)
```

The [proof](examples/proof.hull) refers to those goals by name.

```text
lift := fn(g) fn(p) comb(refl(g), p)
prove identity by beta(lam(x, x)(y))
prove mapped by lift(f)(identity)
```

`verify` checks every goal exactly once. A proof can reuse an earlier completed theorem. The result must be a kernel theorem with no remaining assumptions. Its conclusion must match the specified term up to renaming bound variables. Free variable names and types matter. The checker uses a fresh kernel with no axioms. Scripts have no access to the theorem constructor, theory extensions, raw handles, file operations or native code.

## Expressions

| Form | Meaning |
| --- | --- |
| `x: A` | Declare a free HOL variable. Uppercase type names denote type variables. |
| `f: A -> B -> bool` | Arrows associate to the right. Use `f(x)(y)` for curried application. |
| `lam(x, body)` | Abstract an existing HOL variable. |
| `left = right` | Form a boolean proposition between terms of the same type. |
| `name := expression` | Bind an immutable local value. |
| `fn(a, b) expression` | Capture the lexical environment and evaluate the expression when called. |
| `theorem name : statement by proof` | State and check a local theorem in `check` mode. |

Whitespace separates declarations. Names start with an ASCII letter or underscore and can also contain digits and apostrophes. `--` starts a line comment. Calls bind tighter than equality. Use parentheses for nested equalities. Names must be declared before use. Parameters can shadow outer variables. There are no loops or recursive declarations.

## Rules

| Expression | Result or side condition |
| --- | --- |
| `refl(x)` | Prove `x = x`. |
| `sym(p)` | Reverse an equality using congruence, reflexivity and equality elimination. |
| `trans(p, q)` | Chain proofs of `a = b` and `b = c`. |
| `comb(p, q)` | From `f = g` and `x = y` derive `f(x) = g(y)`. |
| `abs(x, p)` | Abstract both sides of a proved equality when `x` is free in no assumption. |
| `beta(lam(x, body)(arg))` | Reduce one redex via kernel `BETA` followed by capture-avoiding `INST`. |
| `assume(t)` | Introduce a boolean assumption. This leaves an open hypothesis. |
| `mp(p, q)` | From a proof of `a = b` and a proof of `a` derive `b`. |
| `deduct(p, q)` | Equate the conclusions while removing each conclusion from the opposite assumptions. |
| `inst(p, x, t)` | Replace a variable with a term of the same type. |
| `inst_type(p, A, T)` | Replace a type variable. `typeof(t)` gives a term's type. |

## Agent workflow

1. Read the obligations with `hull goals SPEC --json`. This command only lists goals.
2. Run `hull verify SPEC PROOF --json` and repair the first diagnostic. A `?` placeholder always fails with `H400` and displays the goal. The checker may suggest a matching earlier theorem, reflexivity or beta reduction.
3. Accept only a successful `verify` process on the intended specification. Check exit status zero, `mode == "verify"` and `ok == true`. Treat missing output, timeouts and crashes as failures.

JSON diagnostics include a stable code, file, one-based line and byte column, zero-based byte offset, byte length, source line, goal, target, expected and actual values, hint and closure call trace. Human diagnostics go to standard error. JSON uses standard output. Exit status 1 reports a rejected input and 2 reports a command or file error.

Files are limited to 64 KiB, identifiers to 64 bytes and syntax nesting to 64 levels. Evaluation also limits depth and charges a shared budget of 100,000 visits for expressions, terms and types. Use OS time and memory limits for hostile workloads. The kernel port, the binding between input and target, and the executable itself have not been formally verified.

Run `./abyss test-pods` for kernel, language and CLI tests. See [the source attribution](LICENSE) for the HOL Light reference.
