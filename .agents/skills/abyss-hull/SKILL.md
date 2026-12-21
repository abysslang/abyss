---
name: abyss-hull
description: >-
  Write, repair and verify .hull proofs in Abyss using Hull's HOL kernel.
  Use for reusable proof functions, Hull JSON diagnostics, check, goals,
  verify and binary verification of linked x86-64 byte functions against
  independent .spec contracts, including byte arithmetic, conditional
  branches, overflow and counterexamples for two inputs.
---

# Proving goals with Hull

## Pick the right task

- **Independent verification.** Keep the supplied specification and trusted checker fixed. Edit the proof file only. If asked to design a specification too, state its assumptions and separate that work from proving it. A goal written by the proof author needs independent review before it can stand for an external requirement.
- **Exploration.** For a self-contained theorem, use `theorem name : statement by proof` in a `.hull` file and run `./hull check FILE --json`. Report this as a check of the authored statement.
- **Linked byte functions.** For a final x86-64 executable and byte contract, use the binary workflow below.
- **Missing model.** A declaration such as `run: A -> B` gives an uninterpreted function. A successful `refl(run(x))` establishes only reflexivity. Identify missing semantics or missing links to actual bytes before making a program-level claim.

## Verify an executable

1. Pin the checker, independent `.spec` and final linked ELF. Require a global symbol in a Linux x86-64 non-PIE executable with a static symbol table. Check the intended ABI independently. Hull assumes `DIL` for the first input, `SIL` for an optional second input and `AL` for the result. See the [build examples](../../../pods/hull/README.md#linked-byte-functions).
2. Read `byte flags = one zero x5 n4 x3 n2 x1 n0` as output bits 7 down to 0. Read `pair sat_add = select(carry(x,y),full,add(x,y))` as unsigned saturation at 255. Keep expected results independent of the implementation. Use [pair expressions](../../../pods/hull/README.md#two-byte-inputs) for two operands. Check signedness carefully. Addition and subtraction wrap. Use `carry` and `borrow` for unsigned boundaries, `overflow` and `sub_overflow` for signed ones, `lt` for unsigned comparison and `slt` for signed comparison.
3. Save `prove result by normalize(machine)` in a proof file. Run `./hull binary ELF SPEC PROOF --json`. Hull supplies `machine`. The `goals` command reads logical specifications only. To check several symbols, reuse the proof and run `binary` once per contract.
4. For `H501` inspect the contract grammar. For `H502` inspect the symbol, ELF type and executable mapping. For `H503` inspect the reported offset in the named function. Unsupported instructions or branches leave verification incomplete. For `H504` reject the result and retain all three files and the checker version.
5. For `H402` with `counterexample`, report `x`, `y`, `expected` and `actual`. The actual value comes from the decoded model. Reproduce the input in a trusted test build when possible. Check the ABI, signedness and instruction sequence. Preserve the requirement. If authorized to repair the implementation, change the code, relink and rerun. Without a witness, check the proof term first.
6. Require exit status 0, `ok: true`, `mode: "binary"`, the intended `symbol` and `contract`, and exactly one proved `result`. Verify `inputs` equals 256 for `byte` or 65536 for `pair`. Reject any counterexample. Record the artifact, address, bytes and coverage. Recheck after relinking.

A `byte` proof covers symbolic input bits. A `pair` check enumerates the full finite domain and proves equality of the encoded output diagrams and local gate rows. The kernel relies on extraction, decoding, circuit evaluation, coverage and translation. Report this [trust boundary](../../../pods/hull/README.md#trust-boundary) and limit claims to the low byte at return. The caller, loader, compiler and complete program remain outside the result.

Run `./abyss test-pods` for the repository integration suite on Linux x86-64. The [binary tests](../../../scripts/test_hull_binary.py) include a single failing input at `(255,255)`, altered branches and immediates, malformed files, unsupported code and wrong proofs.

## Run the logical proof loop

Use the trusted executable specified by the user. For local work in an Abyss checkout, the commands below run from the root. Build a missing development binary with `./abyss b-hull`. Keep a supplied pinned checker unchanged.

1. Run `./hull goals SPEC --json`. Record the nonempty list of goal names and targets. Read variable declarations and exact expressions from `SPEC`. The annotated target text in JSON is for display.
2. Start with a useful dependency. Write `prove name by ?` for the first unsolved goal. Run `./hull verify SPEC PROOF --json`. A hole always fails. Use its target and hint to choose the next step.
3. Replace the hole with a derivation. Bind a repeated step with `name := expression`. A successful `prove` binds a theorem that later proofs can use directly. Separate goals may be proved in dependency order. Do not redeclare names from `SPEC`.
4. Rerun verification after each meaningful repair. Work on the first failure. Keep the current goal, its declarations and the needed lemmas in context. If a target appears false or underspecified, explain the obstruction and preserve the original goal.
5. On the final files, require exit status 0 and valid JSON with `mode` equal to `verify` and `ok` equal to `true`. Compare the returned names and targets to the original list and require `proved: true` for every entry. Inspect the diff for unexpected changes. Report the exact scope, command and number of verified goals. An incomplete run, a timeout or a successful `goals` listing supplies no proof.

## Read and write terms

- In a specification, declare free variables with `x: A`, `y: A` and `f: A -> B`. Uppercase type names introduce type variables. Use `bool` for propositions. Arrows group to the right. Apply a curried function with `f(x)(y)`.
- Write `goal name : statement` in the specification and `prove name by proof` in the proof. Only a boolean term can be a goal. Enclose nested equalities in parentheses. Declare the binder of `lam(x, body)` before use.
- A term `x = y` is a proposition. A rule such as `refl(x)` produces a proof. `lam(x, body)` forms a logical term. `fn(arg) expression` constructs a script closure. Keep reusable steps inside the proof file. There is no proof import mechanism.

## Work backwards from the statement

| Goal shape or need | Proof step |
| --- | --- |
| The sides differ only in bound names | `refl(left)`. Free names and types must match. |
| The left side applies a lambda | `beta(lam(x, body)(arg))` reduces one application. Reverse with `sym` for a redex on the right. |
| Reduce nested applications or lambda bodies | `normalize(t)` proves `t` equal to its beta normal form. |
| Both sides reduce to a common term | If `p` proves `l = m` and `q` proves `r = m`, use `trans(p, sym(q))`. |
| Lift a proof through a function | `comb(refl(f), p)`. For two changing functions use `comb(functionProof, argumentProof)`. |
| Equate lambda bodies under a binder | `abs(x, p)` requires `x` to be free in none of the remaining hypotheses. |
| Rewrite a proved boolean | `mp(eq, p)` needs `eq` proving `a = b` and `p` proving `a`. |
| Prove equality of propositions | `deduct(p, q)` with `p` proving the left from the right and `q` proving the right from the left. Track all other hypotheses. |
| Specialize a lemma | `inst_type(p, A, bool)` replaces a type variable. `inst(p, x, t)` replaces a free variable with a term of the same type. |

Use `assume(t)` to explore a subproof that will discharge `t`. It can never close a goal by itself. When chaining several steps, give each intermediate theorem a name so the first incorrect equality has a short diagnostic.

For the repository's [example specification](../../../pods/hull/examples/spec.hull), a complete proof is

```hull
under := fn(g) fn(p) comb(refl(g), p)
prove identity by beta(lam(x, x)(y))
prove mapped by under(f)(identity)
```

Save the proof as `proof.hull` in a scratch directory. From the repository root, run `./hull verify pods/hull/examples/spec.hull PATH/TO/proof.hull --json`. Expect both `identity` and `mapped` to be proved.

## Repair by diagnostic

Use `file`, `line` and `column` to locate the failure. Inspect `expected`, `actual`, `target` and `hint`. For a closure, follow `trace` from the inner call to the caller. A hint is a candidate until rechecked.

- `H001–H005` indicate invalid syntax or declarations. Inspect the offending token and the file role.
- `H101–H103` and `H201–H205` concern names, arity, argument kinds or types. Check scope, currying and the distinction between propositions and proofs. Run `./hull rules` for exact spellings.
- `H301–H302` indicate a failed rule condition. Check which side each proof concludes and whether the arguments use the same types.
- `H400` marks a hole. `H401` reports a remaining assumption. Replace the assumption with a derivation or discharge it. `H402` means the closed conclusion differs from the target.
- `H403–H406` concern forbidden operations, file roles or obligations. Reconcile proof names with the trusted specification. Keep every obligation.
- `H010` means a resource limit was reached. Reduce nesting, duplication or self-application. A resource failure leaves the question open.
- `H000` and `H011` indicate invocation or file errors. Check the command and input paths before editing proofs.

See the [worked derivations](../../../docs/04-reference/09-hull.md) for closure reuse and assumption discharge. Consult the [pod reference](../../../pods/hull/README.md) for grammar, CLI limits and the trust boundary.
