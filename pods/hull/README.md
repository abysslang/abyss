# Hull

Hull checks proofs in a small higher-order logic. The language can express typed lambda terms, equality, functions that construct proofs and named theorems. All derivations go through the [HOL Light kernel port](hull.a). The experimental [binary checker](#linked-byte-functions) proves the low byte returned by small x86-64 functions in linked executables.

Start with [Proving with Hull](../../docs/04-reference/09-hull.md) for a worked derivation. The [`$abyss-hull` skill](../../.agents/skills/abyss-hull/SKILL.md) gives agents a rule selection and repair workflow.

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
| `normalize(t)` | Derive `t = normal_form(t)` by beta reduction under applications and binders, subject to the term budget. |
| `assume(t)` | Introduce a boolean assumption. This leaves an open hypothesis. |
| `mp(p, q)` | From a proof of `a = b` and a proof of `a` derive `b`. |
| `deduct(p, q)` | Equate the conclusions while removing each conclusion from the opposite assumptions. |
| `inst(p, x, t)` | Replace a variable with a term of the same type. |
| `inst_type(p, A, T)` | Replace a type variable. `typeof(t)` gives a term's type. |

## Linked byte functions

From the repository root on Linux x86-64, build the checker as above. Compile and link a complete [example program](examples/bytes/flags.a).

```sh
d=pods/hull/examples/bytes
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/flags.a" tmp/flags.o
bash scripts/link_object.sh tmp/flags.o -o tmp/flags
./hull binary tmp/flags "$d/flags.spec" "$d/proof.hull" --json
```

The [independent contract](examples/bytes/flags.spec) names one exported function and gives the result bits from bit 7 down to bit 0.

```text
byte flags = one zero x5 n4 x3 n2 x1 n0
```

`x0` is the least significant bit of the argument in `DIL`. Each `n` bit is its complement. `one` and `zero` are constants. This contract sets the top two bits to `10`, copies bits 5, 3 and 1, and inverts bits 4, 2 and 0. No script can change the contract or select a different symbol. Keep the executable, contract and checker under the verifier's control.

The [same proof](examples/bytes/proof.hull) works for all three examples.

```hull
prove result by normalize(machine)
```

1. [ELF extraction](elf.a) reads a little-endian x86-64 `ET_EXEC` file up to 64 MiB. It requires a unique global function in the static symbol table, 1–128 bytes long. The executable section and a single read-only executable load segment must map its address to the same file offset.
2. [Instruction decoding](x86.a) tracks the low bytes of the input and scratch registers through selected encodings of `MOV`, `MOVZX`, `NOT`, immediate `AND`, `OR`, `XOR`, left shift and scaled `LEA`. Each accepted path ends in a final `RET`. Unknown instructions, uninitialized reads, branches, calls and explicit memory operands are rejected.
3. [Goal construction](binary.a) binds `machine` to the eight symbolic output bits passed to a free eight-argument function. Each bit selects one of two arguments. Swapping them expresses negation. Equality for an arbitrary receiving function covers every bit projection. The claim ranges over all 256 input bytes.
4. `normalize` derives a theorem with the original term on the left and its beta normal form on the right. Hull checks the conclusion against the independent contract. No new axiom or kernel rule is needed.

Require exit status zero, `mode: "binary"`, `ok: true` and the single proved goal `result`. Record the input paths and the returned `symbol`, virtual `address` and hexadecimal `bytes`. Verify again after relinking. The printed term uses `machine` and bit names as abbreviations.

The claim covers `AL` at the return instruction given the input in `DIL` and the exact code bytes at entry. It assumes the stated calling convention and ordinary execution of those bytes. It does not cover loader behaviour, stack validity, callers, other functions, the rest of the program or compiler correctness. The ELF reader, decoder, bit encoding and contract translation are trusted alongside the kernel and checking executable. They have not been independently proved.

The implementation follows the proof-producing conversions in HOL Light's [equal.ml](https://github.com/jrh13/hol-light/blob/master/equal.ml) and [compute.ml](https://github.com/jrh13/hol-light/blob/master/compute.ml). The bit model draws on `WORD_EQ_BITS_ALT`, `BIT_WORD_SHL` and the bitwise rules in [Library/words.ml](https://github.com/jrh13/hol-light/blob/master/Library/words.ml). Hull uses its own small selector encoding and x86-64 decoder.

## Verification and diagnostics

| Command | Input | Meaning of success |
| --- | --- | --- |
| `check FILE` | Variables, bindings and `theorem` declarations | All statements in this file were proved. |
| `goals SPEC` | Variables and `goal` declarations | The specification was read. Every entry still has `proved: false`. |
| `verify SPEC PROOF` | The same specification plus a separate file with `prove` declarations | Every goal in the specification was proved exactly once. |
| `binary ELF SPEC PROOF` | Linked executable, byte contract and proof script | The extracted output term meets the byte contract. |

The proof file inherits the variables and types declared in the specification. Use `fn` and `:=` in the proof file for local abstractions. Each invocation starts fresh. Hull has no imports or shared proof library.

### Agent workflow for logical goals

1. Read the obligations with `hull goals SPEC --json`. Record the names and targets. Keep the original file fixed. The rendered targets include type annotations for display.
2. Run `hull verify SPEC PROOF --json` and repair the first diagnostic. A `?` placeholder always fails with `H400` and displays the goal. The checker may suggest a matching earlier theorem, reflexivity or beta reduction.
3. Accept only a successful `verify` process on the intended specification. Check exit status zero, `mode == "verify"` and `ok == true`. Match the returned goals against the original list and require `proved == true` for every entry. Treat missing output, timeouts and crashes as failures.

Hull stops at the first error. Read `file` first because verification can fail while reading either input. For failures inside proof functions, follow `trace` from the innermost call outwards.

| Code | What to inspect |
| --- | --- |
| `H302` | Compare `expected` and `actual` at the failing rule. For `trans`, align the two middle terms. |
| `H400` | Use `target` and `hint` to replace the hole and rerun the checker. |
| `H401` | The first outstanding hypothesis appears in `actual`. Derive it independently or discharge it. |
| `H402` | Compare the conclusion to the target, including the direction of equality and all free names. |
| `H406` | Supply the missing proof named in `goal`. |
| `H501` | Check the count, order and spelling of the output bits. |
| `H502` | Check ELF type, symbol visibility, symbol size and segment mapping. |
| `H503` | Inspect the function at the reported byte offset. The model could not establish a result. |

JSON diagnostics include a stable code, file, one-based line and byte column, zero-based byte offset, byte length, source line, goal, target, expected and actual values, hint and closure call trace. Human diagnostics go to standard error. JSON uses standard output. Exit status 1 reports a rejected input and 2 reports a command or file error.

## Limits and scope

A declaration such as `run: Byte -> Byte` introduces a variable of function type. It specifies no byte width, machine instructions or memory behaviour. Proving `run(x) = run(x)` would establish reflexivity for an arbitrary function. A claim about a binary needs a formal machine model and a checked link between that model and the particular executable.

Text files are limited to 64 KiB, identifiers to 64 bytes and syntax nesting to 64 levels. Evaluation also limits depth and charges a shared budget of 100,000 visits for expressions, terms and types. Use OS time and memory limits for hostile workloads. The kernel port, the binding between input and target, and the executable itself have not been formally verified.

Run `./abyss test-pods` for kernel, language and CLI tests. On Linux x86-64 the [binary suite](../../scripts/test_hull_binary.py) links each fixture through the native and C backends, checks the same proof against both executables, compares every input with an independent reference, and exercises rejected inputs. See [the source attribution](LICENSE) for the HOL Light reference.
