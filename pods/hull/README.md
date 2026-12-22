# Hull

Hull checks proofs in a small higher-order logic. The language can express typed lambda terms, equality, functions that construct proofs and named theorems. All derivations go through the [HOL Light kernel port](hull.a). The experimental [binary checker](#linked-byte-functions) checks the returned bits of small linked x86-64 functions up to 64 bits wide.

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

The [same proof](examples/bytes/proof.hull) works for both `byte` and `pair` contracts.

```hull
prove result by normalize(machine)
```

For a `byte` contract, [Hull](binary.a) passes the eight symbolic output bits to an arbitrary eight-argument function. Each bit selects one of two arguments. Swapping the arguments expresses negation. Equality for every receiving function covers every bit projection. One symbolic proof covers all 256 input bytes.

### Two byte inputs

The [arithmetic program](examples/pairs/arithmetic.a) exports 14 functions. The [saturating addition contract](examples/pairs/sat_add.spec) requires the mathematical sum up to 255 and returns 255 above that limit.

```text
pair sat_add = select(carry(x, y), full, add(x, y))
```

```sh
d=pods/hull/examples/pairs
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/arithmetic.a" tmp/arithmetic.o
bash scripts/link_object.sh tmp/arithmetic.o -o tmp/arithmetic
./hull binary tmp/arithmetic "$d/sat_add.spec" pods/hull/examples/bytes/proof.hull --json
```

### Symbolic word contracts

```text
pair u64 sat64 = select(carry(x, y), full, add(x, y))
```

```hull
prove result by bdd(machine)
```

Run the [word examples](examples/words/words.a) with their separate [proof](examples/words/proof.hull).

```sh
d=pods/hull/examples/words
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/words.a" tmp/words.o
bash scripts/link_object.sh tmp/words.o -o tmp/words
./hull binary tmp/words "$d/sat64.spec" "$d/proof.hull" --json
```

`pair` accepts `u8`, `u16`, `u32` or `u64` before the function name. Omitting the width selects `u8`. Both inputs and the result have the selected width `w`. Check the ABI against the actual signature independently. A boolean comparison returning only `AL` needs a byte contract or an explicit widening in the function. Every expression returns a word, including predicates, which produce 0 or 1. Signed operations interpret the same bits as two's complement. The legacy `normalize(machine)` expression invokes the same conversion for `pair`. Ordinary HOL terms still use beta normalization.

| Form | Meaning |
| --- | --- |
| `x`, `y` | Low `w` bits of `RDI` and `RSI` |
| `zero`, `one`, `full` | 0, 1, 2^w − 1 |
| `4294967296` | Unsigned decimal literal checked against the declared width |
| `add(a,b)`, `sub(a,b)` | Sum or difference modulo 2^w |
| `carry(a,b)`, `borrow(a,b)` | Unsigned sum above `full` or difference below zero |
| `overflow(a,b)`, `sub_overflow(a,b)` | Signed sum or difference outside the signed range of `w` bits |
| `eq(a,b)`, `lt(a,b)`, `slt(a,b)` | Equality, unsigned less than, signed less than |
| `and(a,b)`, `or(a,b)`, `xor(a,b)` | Bitwise operations |
| `select(c,a,b)` | Choose `a` for nonzero `c` and `b` for zero |

For example, `pair distance8 = select(lt(x,y),sub(y,x),sub(x,y))` specifies the absolute difference. Use `hull rules` for a compact list. Expressions allow up to 12 nesting levels including leaves.

### Preconditions and postconditions

```text
pair u64 add64
requires eq(carry(x, y), zero)
ensures eq(lt(result, x), zero)
```

Under the no-carry precondition the sum cannot be smaller than `x`. An optional `requires` restricts the inputs. Follow it with either `= expression` for an exact value or `ensures predicate` for a relation. Only the latter can refer to `result`. See the [contract examples](examples/contracts/) for both forms.

Predicates include comparisons, flags, 0, 1, bitwise operations on predicates and `select` with predicate branches. A postcondition must mention an observation. Review it for relevance. A tautology such as `eq(result,result)` states no useful functional property.

Hull compares guarded outputs for equality and proves each implication by comparing `ite(guard, predicate, 1)` to 1. It also finds a satisfying assignment for the guard and checks it against both the circuit and numeric contract. `admitted` gives one such input. `H505` rejects an empty input domain. The `inputs` field always counts the unrestricted symbolic domain.

### Bounds for one byte read

```text
read read_next length 16
requires lt(x, 15)
ensures and(eq(offset, add(x, 1)), eq(result, byte))
```

```sh
d=pods/hull/examples/reads
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/reads.a" tmp/reads.o
bash scripts/link_object.sh tmp/reads.o -o tmp/reads
./hull binary tmp/reads "$d/read_next.spec" pods/hull/examples/words/proof.hull --json
```

Use `read` for an exported `fn(p &u8, index u64) u8`. The caller must supply a live, initialized, readable, contiguous region of the stated positive decimal length starting at `RDI`. Its addresses must be valid without wrapping. `x` is the unsigned 64-bit index in `RSI`. No absolute address enters the proof. Only a full-width register copy preserves the original pointer. The decoder accepts one indexed `MOVZX` byte load with scale 1, 2, 4 or 8 and an optional signed displacement. It rejects branches in this mode, other explicit accesses, untracked bases and unknown offset bits.

The checker always proves `offset < length` for every admitted index. `offset` is the effective displacement from the original base after 64-bit machine arithmetic. That property concerns the final address. Intermediate additions can wrap. The optional `ensures` clause can also compare `offset`, the arbitrary loaded `byte` and `result` (the low byte of `RAX`), all represented as zero-extended words. Use `eq(result,byte)` to require that the function returns the loaded value. Neither `byte` nor `offset` can restrict the precondition. Omitting `ensures` leaves the bounds obligation intact.

The report gives `read.length`, `read.size` and `read.pc`, the instruction offset from the function entry. `input_bits: 72` counts the index and the eight unconstrained bits of the loaded byte. `H402` with `counterexample.offset >= counterexample.length` identifies an out-of-bounds read. Never run this witness on the buffer. A failed in-bounds postcondition additionally reports `byte` and `result`. Hull does not execute the binary.

This proof depends on the pointer and region assumptions, extraction of the effective address and the machine model. It excludes caller validation, allocation lifetime, the implicit stack access at `RET`, concurrent modification and whole-program memory safety.

### Whole-buffer updates

```text
buffer swap length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y)), store(y, old(x))
```

```sh
d=pods/hull/examples/buffers
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/buffers.a" tmp/buffers.o
bash scripts/link_object.sh tmp/buffers.o -o tmp/buffers
./hull binary tmp/buffers "$d/swap.spec" pods/hull/examples/words/proof.hull --json
```

The [examples](examples/buffers/) use `fn(p &u8, i, j u64)` with the pointer in RDI and indices `x` and `y` in RSI and RDX. Assume a live, initialized, contiguous, readable and writable buffer with valid nonwrapping addresses, separate from the stack and code, and exclusive access throughout the call. The proof covers straight-line byte operations and the final buffer. It excludes caller validity, the return stack, concurrency and other program code.

A mandatory `ensures` lists updates in order or says `unchanged`. Every `old(index)` uses the entry state. Byte constants from 0 to 255 are also valid. At coincident destinations the last update wins. All other bytes retain their entry values. Each machine access and each specified address must be in bounds under the optional precondition, even for an overwritten store.

The [memory model](memory.a) tracks offsets through 64-bit pointer copies, LEA and ADD. It represents initial reads by fresh symbolic bytes selected consistently at equal addresses. Loads fold earlier stores in instruction order. The [contract](buffer.a) compares the two final bytes at an arbitrary 64-bit offset. This follows the functional update definition in HOL Light’s `Examples/mccarthy.ml` and pointwise equality in `class.ml`. The translation remains trusted. All equality and bounds obligations go through the existing kernel without a new axiom.

In JSON `inputs` counts the unrestricted index pairs. `buffer.symbolic_bits` also includes the 64 probe bits and eight bits per symbolic initial byte. `buffer.accesses` lists each read or write and its function-relative PC. On failure inspect `counterexample.initial`, `offset` and `failure`. A postcondition failure gives the expected and actual final byte. Never execute an out-of-bounds witness.

Limits are 16 accesses, 16 contract updates, 16 distinct initial lookups including the probe, 8192 gates and 65536 selector reductions. The BDD orders initial data before interleaved index and probe bits. A limit failure leaves the property unproved.

### How binary verification works

1. The [ELF reader](elf.a) reads a little-endian x86-64 `ET_EXEC` file up to 64 MiB. It requires a unique global function in the static symbol table, 1–128 bytes long. The executable section and a single read-only executable load segment must map its address to the same file offset.
2. The [decoder](x86.a) tracks individual register bits, including unknown upper bits, partial writes, 32-bit zero extension and flags. It accepts selected register and immediate encodings of `MOV`, `MOVZX`, `MOVSX`, `LEA`, `NOT`, `AND`, `OR`, `XOR`, shifts, `ADD`, `SUB`, `CMP`, `SETcc` and `CMOVcc`. It explores both sides of supported forward conditional jumps, then combines their returns in a [selector circuit](circuit.a). Each path must reach `RET`. Unknown instructions, uninitialized reads, overlapping instructions, uncovered bytes, parity conditions, backward jumps and calls fail verification. Only `read` and `buffer` permit explicit memory operands. The limits are 96 instruction visits across all paths and 8,192 gates for the function and contract together.
3. For `pair` and `read`, the [contract](pair.a) builds its own circuit for arithmetic and comparison. For example, the decoder subtracts using complemented addition and the contract tracks borrow directly. Hull constructs the HOL goal from the two raw circuits and the chosen output lanes.
4. The [BDD conversion](bdd.a) reduces each reachable selector using the variable order `x(w−1), y(w−1), …, x0, y0`. It constructs proofs only for reachable wires, shares equal branches and caches each distinct selector application together with its theorem. The kernel reuses unchanged terms and hypotheses. Its growing tables release obsolete storage while handles retain their owner and index. It stops after 32,768 distinct operations for scalar and read contracts, or 65,536 for buffer contracts. Some circuits require exponentially many nodes. Reaching the limit leaves the result unproved.
5. The [Shannon lemmas](shannon.a) justify splitting, merging and eliminating branches. The kernel chains the two conversions per output bit, combines the bit equalities, and checks the closed conclusion against the original goal. A matching pair of BDD handles alone cannot close a goal.

Require exit status zero, `mode: "binary"`, `ok: true` and the single proved goal `result`. Record the input paths, `symbol`, `contract`, virtual `address` and hexadecimal `bytes`. Recheck after relinking. For `pair` and `read` require `method: "bdd"` and the intended `width`. The field `inputs` gives the size of the domain, 2 raised to `input_bits`. A 64-bit pair has 128 symbolic bits. No exhaustive input loop runs. `gates` counts circuit gates, `steps` counts distinct selector reductions and `nodes` counts allocated nonterminal decision nodes. Use an arbitrary-precision JSON reader for wide values.

On disagreement Hull follows a differing branch to a witness and replays that input through the circuit and a separate numeric interpretation of the contract. For a pair, read `counterexample.x`, `y`, `expected` and `actual`. With `ensures`, the last two are predicate values and `result` gives the returned word. The witness need not be the smallest possible pair. Specifying wrapping addition for `sat_add` fails at `(1,255)` with expected 0 and actual 255.

### Trust boundary

For `byte` and `pair` the claim covers the low `w` bits of `RAX` at return under the supplied register contract. For `byte` this means `DIL` to `AL`. For `pair`, `read` and `buffer` the theorem is conditional on three explicit laws of binary selection. Writing `m` for the selector and `T` and `F` for its two values, the laws are

```text
m T = (λa b. a)
m F = (λa b. b)
(λp v. p v) = (λp v. m v (p T) (p F))
```

The last law is Shannon expansion. The checker discharges these hypotheses into the statement using the equality encoding of implication. The result has no open assumptions or added axioms. The standard two-valued selector satisfies the laws. The kernel checks the conditional equality of the raw output terms. Neither correct enumeration nor correct BDD canonicalization is a premise of that equality.

The binding to hardware still depends on the ABI, the ELF reader, the decoder, instruction semantics, contract translation and the construction of the raw goal. The checker and kernel executables remain trusted. Loader behaviour, stack validity, callers, other functions, the complete program and compiler correctness remain outside the claim.

The implementation draws on HOL Light's proof-producing conversions in [equal.ml](https://github.com/jrh13/hol-light/blob/master/equal.ml) and [compute.ml](https://github.com/jrh13/hol-light/blob/master/compute.ml), bit recurrences `BIT_WORD_ADD_CLAUSES` and `BIT_WORD_SUB_CLAUSES` in [Library/words.ml](https://github.com/jrh13/hol-light/blob/master/Library/words.ml), and sharing by variable and children in [Library/bdd.ml](https://github.com/jrh13/hol-light/blob/master/Library/bdd.ml). The discharge step follows the conjunction and implication constructions in [bool.ml](https://github.com/jrh13/hol-light/blob/master/bool.ml). Hull uses its own selector encoding and x86 decoder.

## Verification and diagnostics

| Command | Input | Meaning of success |
| --- | --- | --- |
| `check FILE` | Variables, bindings and `theorem` declarations | All statements in this file were proved. |
| `goals SPEC` | Variables and `goal` declarations | The specification was read. Every entry still has `proved: false`. |
| `verify SPEC PROOF` | The same specification plus a separate file with `prove` declarations | Every goal in the specification was proved exactly once. |
| `binary ELF SPEC PROOF` | Linked executable, `byte`, `pair`, `read` or `buffer` contract and proof script | The extracted function meets the contract under the documented model. |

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
| `H501` | Check the output bits or the operands and operations in the word expression. Check the width and decimal range. |
| `H502` | Check ELF type, symbol visibility, symbol size and segment mapping. |
| `H503` | Inspect the function at the reported byte offset. The model could not establish a result. |
| `H504` | Certificate validation or witness replay failed. Reject the result and retain the inputs for investigation. |
| `H505` | No input satisfies `requires`. Review the intended domain and word width. |

JSON diagnostics include a stable code, file, one-based line and byte column, zero-based byte offset, byte length, source line, goal, target, expected and actual values, hint and closure call trace. Human diagnostics go to standard error. JSON uses standard output. Exit status 1 reports a rejected input and 2 reports a command or file error.

## Limits and scope

A declaration such as `run: Byte -> Byte` introduces a variable of function type. It specifies no byte width, machine instructions or memory behaviour. Proving `run(x) = run(x)` would establish reflexivity for an arbitrary function. A claim about a binary needs a formal machine model and a checked link between that model and the particular executable.

Text files are limited to 64 KiB, identifiers to 64 bytes and syntax nesting to 64 levels. Evaluation also limits depth and charges a shared budget of 100,000 visits for expressions, terms and types. Use OS time and memory limits for hostile workloads. The kernel port, the binding between input and target, and the executable itself have not been formally verified.

Run `./abyss test-pods` for kernel, language and CLI tests. On Linux x86-64 the [binary suite](../../scripts/test_hull_binary.py) links each fixture through the native and C backends, checks the same proof against both executables, compares all byte inputs and selected wide boundary values with an independent reference, and exercises rejected inputs. See [the source attribution](LICENSE) for the HOL Light reference.
