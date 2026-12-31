# Seal

Seal checks proofs in a small higher-order logic. The language can express typed lambda terms, equality, functions that construct proofs and named theorems. All derivations go through the [HOL Light kernel port](seal.a). The experimental [binary checker](#linked-byte-functions) checks word results, memory transformations and [composed function contracts](#function-manifests) on linked x86-64 code.

Start with [Proving with Seal](../../docs/04-reference/09-seal.md) for a worked derivation. The [`$abyss-seal` skill](../../.agents/skills/abyss-seal/SKILL.md) gives agents a rule selection and repair workflow.

## Quick start

From the repository root, run

```sh
./abyss b-seal
./seal rules
./seal check pods/seal/examples/identity.seal
./seal goals pods/seal/examples/spec.seal --json
./seal verify pods/seal/examples/spec.seal pods/seal/examples/proof.seal --json
```

`./abyss seal` also builds and runs the tool. Use the driver or Sonar's GCC build for C output. The TinyCC fallback in this repository narrows the kernel's 128-bit handles.

## Keep the goal independent

`check FILE` checks a complete file containing its own theorem statements. Editing both sides of that file can change what has been proved. For automated verification, keep the specification under the verifier's control and give the proof author write access only to the proof file. Pin the checker binary separately.

The [specification](examples/spec.seal) declares typed variables and named goals.

```text
x: A
y: A
f: A -> B

goal identity : lam(x, x)(y) = y
goal mapped : f(lam(x, x)(y)) = f(y)
```

The [proof](examples/proof.seal) refers to those goals by name.

```text
import tactics

prove identity by beta(lam(x, x)(y))
prove mapped by lift(f)(identity)
```

`verify` checks every goal exactly once. A proof can reuse an earlier completed theorem. The result must be a kernel theorem with no remaining assumptions. Its conclusion must match the specified term up to renaming bound variables. Free variable names and types matter. The checker uses a fresh kernel with no axioms. Scripts have no access to the theorem constructor, theory extensions, raw handles, file operations or native code.

## Tactic modules

`import tactics` loads the [embedded Seal library](std/tactics.seal). The functions `lift(f)(p)` and `atArg(x)(p)` apply congruence, `chain(p,q,r)` composes three equalities and `byReduction(a,b)` proves equality by reducing both sides to a common term. `thenConv(first,second)(a,middle)` composes two conversions at an explicit intermediate term. `joinConv(conv)(a,b)` joins conversions with a common result. The kernel checks the intermediate terms and the final conclusion. The library adds no inference rules.

For a project library, save the following as `project.seal`.

```seal
import tactics
underTwo := fn(f,g,p) lift(f)(lift(g)(p))
```

Start the proof with `import project`. Pass `--module project.seal` to `check`, `verify` or `binary`. Repeat the flag for dependencies, up to 16 files. The module name is the filename without `.seal`. Only the caller supplies files. An import accepts an identifier and never resolves a path.

Put imports first. A module exports only `name := fn(...) expression` declarations. Its closures see primitive rules, earlier module functions and explicit dependencies. Pass proof variables and conversions as arguments. Repeated imports share one definition. Cycles, collisions, goal declarations, imported assumptions masquerading as closed proofs and imports in goal files fail. A diagnostic points to the failing file and includes the caller files in `trace`.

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
d=pods/seal/examples/bytes
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/flags.a" tmp/flags.o
bash scripts/link_object.sh tmp/flags.o -o tmp/flags
./seal binary tmp/flags "$d/flags.spec.seal" "$d/proof.seal" --json
```

The [independent contract](examples/bytes/flags.spec.seal) names one exported function and gives the result bits from bit 7 down to bit 0.

```text
byte flags = one zero x5 n4 x3 n2 x1 n0
```

`x0` is the least significant bit of the argument in `DIL`. Each `n` bit is its complement. `one` and `zero` are constants. This contract sets the top two bits to `10`, copies bits 5, 3 and 1, and inverts bits 4, 2 and 0. No script can change the contract or select a different symbol. Keep the executable, contract and checker under the verifier's control.

The [same proof](examples/bytes/proof.seal) works for both `byte` and `pair` contracts.

```seal
prove result by normalize(machine)
```

For a `byte` contract, [Seal](binary.a) passes the eight symbolic output bits to an arbitrary eight-argument function. Each bit selects one of two arguments. Swapping the arguments expresses negation. Equality for every receiving function covers every bit projection. One symbolic proof covers all 256 input bytes.

### Two byte inputs

The [arithmetic program](examples/pairs/arithmetic.a) exports 14 functions. The [saturating addition contract](examples/pairs/sat_add.spec.seal) requires the mathematical sum up to 255 and returns 255 above that limit.

```text
pair sat_add = select(carry(x, y), full, add(x, y))
```

```sh
d=pods/seal/examples/pairs
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/arithmetic.a" tmp/arithmetic.o
bash scripts/link_object.sh tmp/arithmetic.o -o tmp/arithmetic
./seal binary tmp/arithmetic "$d/sat_add.spec.seal" pods/seal/examples/bytes/proof.seal --json
```

### Symbolic word contracts

```text
pair u64 sat64 = select(carry(x, y), full, add(x, y))
```

```seal
prove result by bdd(machine)
```

Run the [word examples](examples/words/words.a) with their separate [proof](examples/words/proof.seal).

```sh
d=pods/seal/examples/words
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/words.a" tmp/words.o
bash scripts/link_object.sh tmp/words.o -o tmp/words
./seal binary tmp/words "$d/sat64.spec.seal" "$d/proof.seal" --json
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

For example, `pair distance8 = select(lt(x,y),sub(y,x),sub(x,y))` specifies the absolute difference. Use `seal rules` for a compact list. Expressions allow up to 12 nesting levels including leaves.

### Preconditions and postconditions

```text
pair u64 add64
requires eq(carry(x, y), zero)
ensures eq(lt(result, x), zero)
```

Under the no-carry precondition the sum cannot be smaller than `x`. An optional `requires` restricts the inputs. Follow it with either `= expression` for an exact value or `ensures predicate` for a relation. Only the latter can refer to `result`. See the [contract examples](examples/contracts/) for both forms.

Predicates include comparisons, flags, 0, 1, bitwise operations on predicates and `select` with predicate branches. A postcondition must mention an observation. Review it for relevance. A tautology such as `eq(result,result)` states no useful functional property.

Seal compares guarded outputs for equality and proves each implication by comparing `ite(guard, predicate, 1)` to 1. It also finds a satisfying assignment for the guard and checks it against both the circuit and numeric contract. `admitted` gives one such input. `S505` rejects an empty input domain. The `inputs` field always counts the unrestricted symbolic domain.

### Bounds for one byte read

```text
read read_next length 16
requires lt(x, 15)
ensures and(eq(offset, add(x, 1)), eq(result, byte))
```

```sh
d=pods/seal/examples/reads
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/reads.a" tmp/reads.o
bash scripts/link_object.sh tmp/reads.o -o tmp/reads
./seal binary tmp/reads "$d/read_next.spec.seal" pods/seal/examples/words/proof.seal --json
```

Use `read` for an exported `fn(p &u8, index u64) u8`. The caller must supply a live, initialized, readable, contiguous region of the stated positive decimal length starting at `RDI`. Its addresses must be valid without wrapping. `x` is the unsigned 64-bit index in `RSI`. No absolute address enters the proof. Only a full-width register copy preserves the original pointer. The decoder accepts one indexed `MOVZX` byte load with scale 1, 2, 4 or 8 and an optional signed displacement. It rejects branches in this mode, other explicit accesses, untracked bases and unknown offset bits.

The checker always proves `offset < length` for every admitted index. `offset` is the effective displacement from the original base after 64-bit machine arithmetic. That property concerns the final address. Intermediate additions can wrap. The optional `ensures` clause can also compare `offset`, the arbitrary loaded `byte` and `result` (the low byte of `RAX`), all represented as zero-extended words. Use `eq(result,byte)` to require that the function returns the loaded value. Neither `byte` nor `offset` can restrict the precondition. Omitting `ensures` leaves the bounds obligation intact.

The report gives `read.length`, `read.size` and `read.pc`, the instruction offset from the function entry. `input_bits: 72` counts the index and the eight unconstrained bits of the loaded byte. `S402` with `counterexample.offset >= counterexample.length` identifies an out-of-bounds read. Never run this witness on the buffer. A failed in-bounds postcondition additionally reports `byte` and `result`. Seal does not execute the binary.

This proof depends on the pointer and region assumptions, extraction of the effective address and the machine model. It excludes caller validation, allocation lifetime, the implicit stack access at `RET`, concurrent modification and whole-program memory safety.

### Whole-buffer updates

```text
buffer swap length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y)), store(y, old(x))
```

```sh
d=pods/seal/examples/buffers
ABYSS_DEV="$PWD" ./tmp/abyssc-current b --emit-obj --hosted -O2 "$d/buffers.a" tmp/buffers.o
bash scripts/link_object.sh tmp/buffers.o -o tmp/buffers
./seal binary tmp/buffers "$d/swap.spec.seal" pods/seal/examples/words/proof.seal --json
```

The [examples](examples/buffers/) use `fn(p &u8, i, j u64)` with the pointer in RDI and indices `x` and `y` in RSI and RDX. Assume a live, initialized, contiguous, readable and writable buffer with valid nonwrapping addresses, separate from the stack and code, and exclusive access throughout the call. The proof covers byte operations on acyclic paths and the final buffer. It excludes caller validity, the return stack, concurrency and other program code.

A mandatory `ensures` lists updates in order or says `unchanged`. Every `old(index)` uses the entry state. Byte constants from 0 to 255 are also valid. At coincident destinations the last update wins. All other bytes retain their entry values. Each active machine access and specified address must be in bounds under the optional precondition, even for an overwritten store.

```text
buffer copy_if_less length 16 requires lt(y,16)
ensures when(lt(x,y),store(x,old(y)))
```

The [conditional copy](examples/buffers/copy_if_less.spec.seal) allows any `x` when `x >= y`. On that path no access occurs and the buffer stays unchanged. Seal explores both branch successors with complementary path conditions. Every load observes only writes enabled on its path. Every `when` predicate uses the input indices. An inactive update imposes no bounds on its addresses. Access reports list symbolic visits, so a shared suffix may occur more than once. The [branch fixtures](examples/branches/) exercise nested tests and a load after two paths join.

The [memory model](memory.a) tracks offsets through 64-bit pointer copies, LEA and ADD. It represents initial reads by fresh symbolic bytes selected consistently at equal addresses. Loads fold earlier stores in instruction order. The [contract](buffer.a) compares the two final bytes at an arbitrary 64-bit offset. This follows the functional update definition in HOL Light’s `Examples/mccarthy.ml` and pointwise equality in `class.ml`. The translation remains trusted. All equality and bounds obligations go through the existing kernel without a new axiom.

In JSON `inputs` counts the unrestricted index pairs. `buffer.symbolic_bits` also includes the 64 probe bits and eight bits per symbolic initial byte. `buffer.accesses` lists each read or write and its function-relative PC. On failure inspect `counterexample.initial`, `offset` and `failure`. A postcondition failure gives the expected and actual final byte. Never execute an out-of-bounds witness.

Limits are 16 accesses, 16 contract updates, 16 distinct initial lookups including the probe, 8192 gates and 65536 selector reductions. The BDD orders initial data before interleaved index and probe bits. A limit failure leaves the property unproved.

### Scalar fill loops

[The fixture](examples/loops/fill.a) calls [`std/mem.mem_set`](../std/mem.a). Verify the local function in the final native executable and the inlined implementation of `fill` in the GCC executable. Use the same proof for both.

```sh
d=pods/seal/examples/loops
export ABYSS_DEV="$PWD"
./tmp/abyssc-current b -O2 --hosted --emit-obj "$d/fill.a" tmp/fill.o
bash scripts/link_object.sh tmp/fill.o -o tmp/fill
./seal binary tmp/fill "$d/mem_set.spec.seal" pods/seal/examples/words/proof.seal --json
./tmp/abyssc-current b -O2 "$d/fill.a" tmp/fill.c
gcc -Os -fno-tree-loop-distribute-patterns -fcf-protection=none -no-pie tmp/fill.c -o tmp/fill-gcc
./seal binary tmp/fill-gcc "$d/fill.spec.seal" pods/seal/examples/words/proof.seal --json
```

The GCC flags keep a scalar loop in the image and avoid substitution of an external library call. Each result applies to those exact linked bytes. Inspect new code after changing flags or compiler versions.

```text
loop mem_set invariant prefix(r11) ensures fill(value)
```

The ABI passes the base in RDI, the fill byte in SIL and the unsigned 64-bit length `n` in RDX. There is no return-value obligation. `fill(0)` through `fill(255)` specify a constant byte instead. The caller supplies an exclusively writable, contiguous, nonwrapping region of `n` bytes disjoint from code and the private call stack, with valid stack, return address and instruction mappings. A zero length requires no destination access. The frame property concerns modeled buffer memory. Stack traffic belongs to the calling convention.

The [loop checker](loop.a) splits one scalar loop at its backward jump target. It accepts a frameless loop with a short back edge and a final return, or the native fixed 16-byte frame with a near back edge and `leave; ret` exit. Initialization cannot touch buffer memory. The guard must preserve registers. The body must perform a single byte store and preserve the register model outside the selected counter. Unknown bits cannot determine the guard, store or next index. Other layouts, calls, vectorized loops and unmodeled instructions fail closed.

At the header, `i` is the selected counter, `i <= n` and the byte at arbitrary offset `q` equals the fill byte if `q < i` and the original byte otherwise. The verifier uses one symbolic iteration. It packs 29 Boolean outputs into one HOL equality.

| Obligation | Required fact |
| --- | --- |
| Entry | The initialized counter is zero and the empty prefix agrees with the original memory. |
| Bounds | Whenever the body runs, its decoded store offset is below `n`. |
| Progress and limit | The next counter is strictly larger and at most `n`. Thus `n - i` decreases over natural numbers, including at the unsigned boundary. |
| Preservation | Applying the decoded store to the invariant gives the next prefix at every `q`. |
| Exit | Whenever the guard exits, `i = n` and memory agrees with the final fill at every `q`. |

This decomposition follows `CORRECT_WHILE` and `VC_TAC` in HOL Light’s [shallow program semantics](https://github.com/jrh13/hol-light/blob/master/Tutorial/Semantics_of_programming_languages_shallow.ml). [Finite word induction](induction.a) derives the `hol-u64` induction principle inside the HOL kernel without adding an axiom, and checks all generated verification conditions under the selector laws. The loop shape check, machine translation and caller memory assumptions remain trusted.

`input_bits` counts 72 length and byte bits. `loop.symbolic_bits` also counts the arbitrary 64-bit counter, 64-bit probe and eight original byte bits, for 208 total. `head`, `store` and `back` are byte offsets from the function entry. A failed condition reports a symbolic header state. The state may be unreachable and is unsuitable for direct execution.

### Custom loop invariants and two-region transfers

Proof scripts for `loop` contracts automatically load the embedded [`std/loops.seal`](std/loops.seal) module, which defines `prefix` and `suffix`:

```seal
prefix := fn(i,n,q,old,value) select(lt(q,i),value,old)
suffix := fn(i,n,q,old,value) select(and(le(i,q),lt(q,n)),value,old)
```

Before `prove result by bdd(machine)`, a proof script or imported module may define custom invariant functions `fn(i,n,q,old,value)` and optional counter constraints `fn(i,n)` using the symbolic word operations `lt`, `le`, `eq`, `and`, `or`, `not`, `select`, `add`, `sub` and `xor`. Type or width mismatches in those symbolic expressions fail with `S506`.

The [transfer fixtures](examples/transfers/) verify [`std/mem.mem_copy`](../std/mem.a) and [`std/mem.mem_move`](../std/mem.a) on both native and GCC binaries:

```text
loop mem_copy invariant copied(r11) where within ensures copy
loop copy_bytes invariant copied(rax) where within ensures copy returns dest
loop mem_move invariant prefix(r11),suffix(r11) ensures move
loop move_bytes invariant prefix(rax),suffix(rdx) ensures move returns dest
```

- `copy` assumes two disjoint regions (`dest` in RDI, `source` in RSI, unsigned 64-bit length `n` in RDX) and adds a `read` bounds obligation alongside `entry`, `bounds`, `progress`, `limit`, `preservation` and `exit`.
- `move` allows overlapping regions, checks both a forward loop (`prefix`, variant `n - i`) and a reverse loop (`suffix`, variant `i`), and adds an `overlap` obligation proving that earlier writes do not corrupt unread source bytes.
- Adding `returns dest` requires the function to return the original destination pointer in `RAX`.
- Transfer loops use `input_bits: 64` and `loop.symbolic_bits: 216`. Two-direction `move` contracts allow up to `131072` BDD operations.

### Function manifests

A `.spec.seal` file beginning with `fn` declares functions in proof order. The last function is the entry being reported. The whole manifest has one goal. Keep the executable, manifest and checker fixed independently of the proof script.

```sh
./abyss b-seal
mkdir -p tmp
dir=pods/seal/examples/functions
ABYSS_DEV="$PWD" ./tmp/abyssc-current b -O2 --hosted --emit-obj "$dir/functions.a" tmp/functions.o
bash scripts/link_object.sh tmp/functions.o -o tmp/functions
./seal binary tmp/functions "$dir/mem_zero.spec.seal" pods/seal/examples/words/proof.seal --json
```

```text
fn mem_set(d:ptr, value:u8, n:u64)
region(d,n) modifies(d,0,n)
invariant i fill(d,value,n) variant sub(n,i)
ensures fill(d,value,n)

fn mem_zero(d:ptr, n:u64)
region(d,n) modifies(d,0,n)
ensures fill(d,0,n)
```

The [manifest checker](manifest.a) looks up each local or global function and validates its kernel certificate before making a summary available. At a direct `E8` call the [graph walker](cfg.a) resolves the signed displacement in the linked image. [Call handling](calls.a) checks alignment, actual arguments, separated regions, lengths, preconditions and frame permissions. It invalidates caller-saved registers and flags. Exact scalar results can be substituted directly. For a relation, the checker creates independent return and modified values, then constrains them with the proved postconditions. `old` refers to memory on entry to that call. See [two dependent calls](examples/functions/advance_twice.spec.seal). Fixed `modifies` clauses up to 128 bytes are split internally into scalar chunks, subject to the symbolic input budget. Wider or symbolic lengths still require containment in the caller frame. The checker treats the affected object as opaque until return, so later reads require a more precise model. A procedure can forward exact fills or a single byte map covering the declared modifications. The map uses an intact source and a fresh arbitrary byte to compare the callee and caller expressions. A summary can borrow one initialized, eight-byte aligned, fixed local object up to 4 KiB, subject to scalar storage and symbolic budgets. The checker imports its contents, checks the frame and copies scalar cells back. Pointer returns and escaping private pointers are excluded. The summary conservatively rejects borrowing when a callee or a summarized dependency stores pointers outside its own stack. See [the local pair](examples/portable/through_local.spec.seal) and [the copy summary](examples/portable/transfer_bytes.spec.seal). A loop step may call a previously proved scalar function without pointer arguments. See [walk](examples/portable/walk.spec.seal).

#### Replaying a certificate

Build the example above and run these commands with an unused output path.

```sh
./seal prove tmp/functions pods/seal/examples/functions/mem_zero.spec.seal -o tmp/zero.vc --json
./seal check tmp/functions pods/seal/examples/functions/mem_zero.spec.seal tmp/zero.vc --json
```

`prove` accepts an optional proof script before `-o`. Both commands here require a `fn` manifest. `binary ELF SPEC [PROOF]` works for every contract form. Its default script uses `bdd(machine)` or `normalize(machine)` for `byte`. Keep using an explicit script when supplying custom loop definitions. The single-file `check FILE` command retains its original meaning.

[SEALVC06](certificate.a) starts with eight ASCII bytes followed by three 32-byte SHA-256 digests of the **entire ELF**, the unmodified specification including any `runtime(libc)` assumption, and the versioned model string. The trace records checks at their instruction offsets, path deductions, unsigned bound propagation, evidence for a nonempty domain when available, the projected or full claim and ordered selector derivations. Each 32-bit word rotates its two high bits into the low positions before canonical encoding in one, two or three bytes. Larger values use a marker and the original four little-endian bytes. BDD step counts occupy four fixed bytes. Dictionary references use ordinal indices. The checker rejects overlong, truncated and trailing data. The final SHA-256 covers the header and trace. The limit is 64 MiB. Keep the ELF and specification alongside the certificate. Pin the checker version separately. These hashes detect changes to the supplied inputs and trace. They provide no signature or author identity.

`check` reads no script or proof modules. It reconstructs the conditions from the supplied inputs, reconstructs the local selector laws from the circuit and checks their HOL derivations, checks deductions against previously established facts and evaluates the domain witness or checks the full guard. Each listed selector step must refer to existing nodes and use already derived subproofs. Missing steps fail instead of starting recursive BDD search. The checker reconstructs HOL theorems, validates conclusions, empty hypothesis sets, numeric induction and conjunction, and requires complete trace consumption. A certificate carries no trusted success flag. A different valid derivation of the same claim can also be accepted. See [the trust boundary](#trust-boundary) for the shared translation and unverified assumptions.

Require exit status zero, `mode` equal to `check`, `ok`, the proved `result`, the intended manifest and `format` equal to `SEALVC06`. Compare `elf_sha256` and `spec_sha256` to independently pinned inputs. Inspect `model`, `certificate_bytes` and the call list. A checker with the wrong specification can prove the wrong requirement.

The version 5 trace records typed IR instructions with absolute PCs, live block metadata, predicate wires, memory accesses, writes, branches, joins, calls, obligations and the generated gate table. [Instruction replay](evidence.a) cross-checks selected encodings against the bytes, including direct control transfers, register ALU operations and ordinary ModR/M moves. It also checks register copies and the scalar ADD/SUB recurrence, partial writes and modeled condition bits for the supported forms. Other instructions still rely on the shared machine interpreter. Regenerate older traces.

[Local rules](local.a) generalize each distinct selector rewrite over at most six Boolean inputs. The checker reconstructs each side with simplification disabled and checks the recorded Shannon derivation. It conjoins these equations with adder, borrow, overflow, comparison, propagation and high-bit lemmas and the manifest goal. The JSON fields `events`, `decoded_rules`, `checked_updates` and `local_lemmas` count event records, independent encoding checks, checked update instances and Boolean equations respectively. `nodes` measures the residual function claims separately. A trace can have zero residual nodes and still contain nontrivial local proofs.

For conditional words the circuit compares the selected arms before merging the comparison bit. It can split either operand of equality or unsigned order. Replay checks the selected side and predicate and includes four local HOL equations for the per-bit comparison and lower-bit result. The translation from 64-bit words to these equations remains trusted. The change to `ir-events-v5` invalidates prior evidence. Regenerate locks and certificates with the same pinned checker.

#### Automatic symbolic memory safety

[Harbor](examples/harbor/main.a) uses generic vectors, arena storage and a GC-allocated result. Run `sonar seal prove --json` and `sonar seal check --json` in its directory. For an existing linked image supply the standard library provider.

```sh
seal bundle prove ./app --library std /path/to/abyss/pods/std/seal --json
seal bundle check ./app --library std /path/to/abyss/pods/std/seal --json
```

A default bundle verifies global `main` and every local contract. Use `--entry main` for its closure alone. Seal generates its entry contract and rejects a replacement spec. Optional `seal/uses` names required static dependencies. Replace old profile locks and remove the `seal` selector from `pod.json`. All package requests now use the same [symbolic CFG](cfg.a), [machine](machine.a), [call rules](calls.a) and certificate format as `fn`. Uncontracted direct callees of the generated entry are analyzed inline. A structural contract can be checked separately while the actual effects on the caller's heap are derived inline.

The standard library ships [slot allocation](../std/seal/specs/take.spec.seal) and [bitmap reset](../std/seal/specs/reset_marks.spec.seal) contracts. A `from` selector limits automatic library matching to the resolved address. A linked region may be `readonly`. See the [span assumptions and product bounds](../../docs/04-reference/09-seal.md#span-contracts). For a nested failure, inspect `failed_symbol` and `symbol_offset` alongside `failed_contract` and the obligation.

The [loop rules](inductive.a) generalize changing scalar inputs, discard dead registers and require the back edge to preserve live pointers and storage. For an inferred initialized prefix, extending the prefix requires a store on every continuing path. Reads of abstract initialized bytes can yield arbitrary values. This proves safety without computing the contents of an entire array. Finite heap shapes can still generate multiple states. Allocation failure, stack-window lifetime, pointer alignment, bounded bulk copies, release and retention through globals are part of the model.

Require exit zero, `mode=check`, `entry=main`, `ok`, `certificate_checked`, `memory_safety` and `end_to_end`. The legacy `replayed` field refers to proof evidence. The target is never invoked. Review [the precise scope](../../docs/04-reference/09-seal.md#check-a-closed-executable) and assumption rows. Retention and allocation bounds do not establish reachability from every conservative root, collector correctness, logical object lifetimes within an arena or termination. The new abstraction and transfer rules remain in the TCB.

#### Virtual calls

[Dispatch](examples/dispatch/main.a) builds a two-interface `Dyn`, calls a method and narrows the handle with `view`. The same machinery handles the general and atomic halves of the standard allocator. Run the [memory tests](../../scripts/test_seal_memory.py) to check both optimization levels and an indirect call with two independently verified implementations.

1. The [lifter](lift.a) recovers a call through a register or a base-relative address, including scaled indices. [Encoding checks](evidence.a) compare these operands against the x86-64 `FF /2` bytes.
2. Hosted analysis follows the actual initialization code. A RIP-relative reference to an exact linked function provides a candidate address. A table load uses the current symbolic memory, including overwrites. A null entry, a data pointer or an address inside a method cannot serve as its entry.
3. For a symbolic choice of methods, the [graph](cfg.a) proves that the possible targets cover the incoming path and checks each guarded call using the regular ABI, summary and frame rules. Two implementations with the same name can have separate addresses. An unresolved call fails with `call_target`.
4. Review `dispatches` in the proof and check reports for the call PC, target name and address. These are edges explored by symbolic verification. The closure also pins address-taken bodies that may never be called.

A standalone contract can state an initial table entry with `slot(table,offset,method)`. An optional fourth argument selects a unique implementation with a direct call or tail transfer to the named dependency. The slot occupies eight bytes inside the declared region. It cannot overlap another declared field. The entry is a precondition and the selected body still needs verification. Hosted `main` obtains its table contents from the ELF and symbolic stores. The ELF resolver, table and target modeling, path coverage, ABI and summary substitution remain in the trusted base.

#### Conservative collection on a populated heap

From [Reef](examples/reef/) run `sonar seal prove --json` and `sonar seal check --json`. Two nested GC lists in different size classes exercise captured stack roots, a reference inside a managed payload, mark bits and sweep. A regression removes child traversal in a temporary build and requires a counterexample. Inspect `snapshot_words`, `scan_windows` and `cell_summaries` for symbolic work. The sample checks membership and values after collection. The [reference](../../docs/04-reference/09-seal.md#native-conservative-collection) describes the scope and the allocation-failure cases.

[Panel](examples/panel/main.a) stores two differently typed gauges inside one boxed record. A GC-backed `List(Dyn(Reading))` holds a receiver for each field. After collection the program checks membership of the list and both receiver addresses, then calls the two `read` implementations through the same call site. The test checks the two distinct linked entry addresses. The result is conditional on successful allocation. The program also handles allocation failure by returning early.

The [memory suite](../../scripts/test_seal_memory.py) repeats the nested list proof with a 1 MiB allocation in place of `gc.collect()`. It checks automatic collection, the last initialized byte and both live buffers. Fixed interior fills can use a bounded byte range on owned storage. The suite also proves a shared Arena list and map with a capacity request rounded from 17 to 32.

The [event format](certificate.a) shares repeated instruction layouts, locations, obligation labels and words during symbolic evidence checking. It encodes consecutive wire identifiers as runs. The tests change an indirect-call event and recompute both the file checksum and the lock digest. The checker still rejects the altered derivation with `S507`. The [BDD builder](bdd.a) creates a HOL variable only when its input level is used. The [circuit](circuit.a) checks dependency order across the graph and allocates BDD and HOL results only for the claim's dependency cone. The machine indexes full offset words, reuses ordered address differences with identical operands and distinguishes strict interior addresses in disjoint live allocations. The [snapshot reader](snapshot.a), state partitions, offset ranges, loop induction, scalar cell substitution, deduction reuse and cone selection remain trusted alongside the lifter and VC generator. Some structural library functions still expand at the caller. A successful instance leaves the universal collector invariant over arbitrary heaps open. Regenerate earlier locks and certificates with `seal/symbolic/10`.

A prover that runs out of BDD work can still report a violation by propagating constraints through the original circuit. The [manifest checker](manifest.a) accepts no proof through this diagnostic path. Hosted witnesses omit inputs outside the dependency cone of the failed obligation and guard.

#### Package verification

From a pod root put one `fn` in `seal/specs/NAME.spec.seal`. Its file stem must match the linked symbol. Put any layout declarations before that function. Optionally add `seal/proofs/NAME.seal`. The default script is `prove result by bdd(machine)`. The [Sonar workflow](../../docs/04-reference/08-pods-and-testing.md#verifying-a-pod-with-seal) links a native ELF and supplies the resolved package directories. To verify an existing executable from another build system, use the same [bundle driver](bundle.a) directly.

```sh
seal bundle prove ./app --entry clear --library std /path/to/abyss/pods/std/seal --json
seal bundle check ./app --entry clear --library std /path/to/abyss/pods/std/seal --json
```

Add `instances` after a function signature to require the same ABI contract at every matching linked address. The [vector example](examples/grove/vector.spec.seal) applies to both local `is_empty` functions in the unoptimized Grove executable. Each member receives a separate check. An inlined body has no separate symbol. Select a local body with `fn value(n:u64) -> u64 from left` when names collide. A chain such as `from main/main/left` walks actual direct calls. Missing or ambiguous targets fail. The checker cannot infer type parameters from a stripped symbol name.

The [closure walk](closure.a) starts at the specified symbol or at hosted `main` followed by the sorted local specification stems. It follows direct calls and tail transfers on both branch arms and conservatively includes address-taken methods in hosted mode. Each named contract is resolved once. Ambiguous providers, unresolved calls and cyclic summary dependencies fail verification. A hosted root can include up to 1024 expanded bodies and at most 32 nested call frames. A callee removed by inlining has no separate edge. Hosted checks list modeled libc imports automatically. Explicit contracts require `runtime(libc)`. The budget is 256 symbols, depth 64, 64 KiB per function body and 64 KiB for the combined manifest. The bundler merges shared layouts by name, ordered fields and types. It rejects conflicting declarations. Each original file still contributes its own exact digest.

Each script must discharge the combined goal. The bundle records one aggregate certificate in `.abyss/seal-cache/` and publishes `seal/seal.lock` after successful verification. The lock binds the whole image, model, selected entry, manifest, certificate and ordered rows with function, contract and proof digests, provider, paths, callees and assumptions. The cache key also covers the built-in tactics. A cache miss requires `prove`. A changed leaf invalidates dependent rows and any change to the whole ELF requires new evidence. `status` compares contents only. Require `check` with `ok` and `replayed` both true in automation. Pin the entry, reviewed contracts, allowable assumptions, image and checker independently. A writable lock cannot establish author identity or guarantee the intended coverage. Discovery, bundling and artifact selection remain trusted for a package claim.

#### Writing a contract

`shl(x,n)` and `shr(x,n)` shift an unsigned word left and logically right, using the low six count bits. See the [bitmap](../std/seal/specs/bit.spec.seal) and [size-class](../std/seal/specs/class_stride.spec.seal) contracts.

| Form | Meaning |
| --- | --- |
| `fn name(a:u8,b:u16,c:u32,d:u64,p:ptr) -> u64` | Up to six SysV integer arguments in RDI, RSI, RDX, RCX, R8, R9. The low declared bits of RAX hold the result. Omit the arrow for a procedure. |
| `region(p,n)`, `disjoint(p,q)` | A valid non-null contiguous object of `n` bytes. Independent input regions must be physically separated by the caller. |
| `alias(view,p)`, `readonly(p)` | Bind a later pointer argument to the exact base of an earlier one. Declare a single region for the object. Read-only permission forbids write grants through every alias. Calls must supply the declared identities and their possible writes must fit the caller frame. Partial overlap and fractional permissions are unsupported. |
| `modifies(p,start,length)` | Permit writes in this half-open byte range. Every executed store must fit in an allowed range and in the object. Private stack and fresh storage are separate. |
| `let(name,e)`, `requires e`, `ensures e` | Name an entry expression, restrict inputs or require a postcondition. Repeated conditions conjoin. Truth means the word 1. Unsatisfiable preconditions fail. |
| `load8(p,i)` through `load64(p,i)`, `old(e)` | Little-endian observations at byte offsets, with widths 8, 16, 32 or 64. Use `old` for the entry state. |
| `ensures store32(p,i,e)` | Require the selected final bytes to equal the low 32 bits of the entry expression. Other widths follow the same rule. Use `modifies` to restrict all writes. |
| `add sub mul div rem and or xor max eq lt le not select implies` | Function syntax, unsigned 64-bit arithmetic, bitwise operations, comparisons and conditionals. For example `eq(result,add(x,1))`. Mask explicitly for narrow wraparound. |
| `slot(table,i,method)` | Require the linked entry address at byte offset `i`. See [virtual calls](#virtual-calls). |
| `link(a,i,h,n)`, `backing(h,i,b,j)` | A nullable pointer field to an `n`-byte object and a backing pointer with capacity read from byte offset `j`. Absent objects have ghost entry fields. Every executed dereference requires a live object. |
| `field(a,i)`, `base(p)`, `offset(p)`, `null(p)`, `fresh(p)`, `fits(p,n)`, `aligned(p)` | Inspect a pointer field, object identity, byte displacement, nullness, allocation provenance, remaining capacity or eight-byte alignment. Pointer alignment assumes aligned bases. |

The prefix forms remain valid. Function contracts also accept hexadecimal integers, parentheses, `--` line comments and infix expressions. From weakest to strongest the levels are `=>` (right associative), `or`, `and`, comparisons (`== != < <= > >=`), `|`, `^`, `&`, `+ -`, `* / %` and unary `not`. Word arithmetic wraps modulo 2^64. Use unsigned comparisons. Use `and` and `or` between predicates for guarded evaluation. The prefix functions `and(x,y)` and `or(x,y)` retain their bitwise meaning. Write separate comparisons for both bounds.

```text
layout Ring { head:u64, count:u64, cap:u64 }
fn ring_init(r:Ring, cap:u64)
region(r,0x18)
modifies(r,0,0x18)
ensures r.head == 0 and r.count == 0 and r.cap == cap
```

A layout declares unsigned fields in order, each aligned to its byte width. `r:Ring` is a pointer argument. `r.cap` expands to `load64(r,16)`. The author still supplies region lengths, write permissions and the intended ABI layout. Packed or pointer fields require explicit observations. See [the packet examples](examples/pktvault/).

The [lifter](lift.a) reads linked x86-64 bytes into [fixed-width operations and basic blocks](ir.a). It checks branch destinations and instruction boundaries. The [machine adapter](machine.a) models SysV slots, address formation, partial writes and condition predicates. It handles selected two- and three-operand `imul` forms and unsigned 64-bit `div` with high and low dividend words. Both the quotient and the remainder are available. Division requires the high half to be smaller than the divisor, ruling out zero and quotient overflow. Contract `mul` wraps at 64 bits and `div` and `rem` require a nonzero divisor. Signed division and arbitrary nonlinear identities remain outside the practical fragment.

The machine adapter tracks all sixteen integer registers, stack-relative frame addresses, saved values, spills, pushes, pops, frame adjustments and `leave`. A return must restore RSP, RBX, RBP and R12–R15. The caller provides enough valid private stack, a protected return address and entry RSP congruent to 8 modulo 16. A leaf with no stack adjustment, calls or tail jumps may use the 128-byte SysV red zone. A direct tail transfer can continue into a uniquely resolved function fragment. A fragment may call a private local leaf without an ABI summary when Seal can check the whole leaf in the same machine state and verify that it does not use RSP, adjust the stack or make further calls. Ordinary calls still require alignment. Inspect `tail` and `leaf` edges separately.

The instruction subset includes memory comparisons, selected memory arithmetic, and `rep stosb` under the SysV clear-direction assumption. Fixed counts up to 4096 expand into checked writes. Larger or symbolic counts require a tracked region base and yield a sealed fill. `pxor xmmN,xmmN` establishes a zero vector. `movups` and `movdqu` may store it, and `movaps` requires proven stack alignment. Calls and loop cuts clear zero facts, and joins intersect them. General vector computation, stack arguments, escaping frame pointers, indirect jumps, open-ended target sets and unbounded recursion remain unsupported. Partial pointer reads fail. The [memory model](model.a) shares symbolic input bytes for overlapping scalar reads and overlays writes along the current path. [Transfer](examples/functions/transfer.spec.seal) exercises six arguments and three objects.

#### Loop cuts and allocation

Write a logical counter name in each `fn` cut. The [portable examples](examples/portable/) exercise indexed loops on native `-O0`, native `-O2` and GCC `-O2 -fno-tree-loop-distribute-patterns`.

```text
fn wipe(xs:ptr, ys:ptr, n:u64)
region(xs,n) region(ys,n) disjoint(xs,ys)
modifies(xs,0,n) modifies(ys,0,n)
invariant i fill(xs,0,n), fill(ys,0,n) variant sub(n,i)
ensures fill(xs,0,n)
ensures fill(ys,0,n)
```

The graph computes immediate dominators and live-in sets. A back edge to a dominating block identifies a natural header. Automatic cuts follow reverse postorder. The header must begin with a comparison using the counter on the left, a load from a tracked stack slot holding the counter, or an indexed load or store in a rotated loop. The rotated case also requires a nonzero rank on entry to each step. Other layouts can fail. The explicit form `invariant OFFSET(counter,live...) predicate variant rank` remains available for pinned builds. Prefer one form per manifest member. Entry establishes the invariant. An arbitrary iteration must preserve the live values, restore the invariant and decrease the unsigned rank on every back edge. Sequential cuts work. Nested cuts, changing unrelated stack slots and memory calls inside a step are unsupported.

An automatic cut can also follow a pointer cursor in a rotated scalar loop. It checks object identity and uses the byte offset as the logical counter. `map(dst,src,n,byte ^ key)` checks an exact one-byte transform of a separate, intact input region. `fold(src,n,0,acc * 31 + byte)` requires one live 64-bit accumulator initialized to the seed and a 64-bit result. The checker generalizes the accumulator at the cut, verifies the recurrence on each back edge and checks the exit value, including the empty and rotated cases. Use the same rule in `invariant` and `ensures` with an explicit decreasing variant. See [the transform](examples/portable/transform.spec.seal) and [the accumulator](examples/portable/accumulate.spec.seal).

A single `fill`, `map` or `fold` postcondition can supply a missing logical cut when a compiler inlines a scalar loop. Earlier writes to separate objects survive the cut. For a scalar scan with an explicit decreasing variant, memory writes may occur on a returning path. Continuing paths must preserve memory. See [slab initialization](examples/slabwal/slab_init.spec.seal) and [allocation](examples/slabwal/slab_alloc.spec.seal). These contracts check frame, bounds and specific outcomes. First-free minimality needs an additional prefix property.

A read-only `u64` callee with a single `fold` postcondition can provide a result to another contract. A nested expression such as `rec.crc == fold(raw,n,0,acc * 31 + byte)` refers to that value. Nonempty folds are abstract scalar values indexed by object identity, last write on that object, length, seed and the exact closed recurrence. The empty fold returns the seed. Distinct snapshots or rules cannot share a result. Use only constants, `byte` and `acc` in a summarized recurrence. Fold facts are postconditions. This abstraction proves agreement with a verified fold without assuming a numerical checksum formula. The [WAL examples](examples/slabwal/) do not model persistence or crash recovery.

Each simultaneous `fill` needs a distinct region, the same count and one checked byte write per iteration. `contains(xs,ys,n,x,y)` requires a Boolean result indicating whether a single index below `n` has both target bytes. A continuation proves a miss and an increment. A hit must return true. A negative result requires exhaustion. An empty rotated loop can bypass the header. See [paired](examples/portable/paired.spec.seal).

The [range rules](cutpoint.a) check a zero-based prefix and an exact one-byte step for `fill`. For `equal(x,y,n)` a step requires equal input bytes, an early false result requires a mismatch at the cursor and true requires exhaustion. For `chain(a,0,h,32,0)` assume a finite acyclic list of separated 32-byte nodes rooted at offset zero, linked through offset zero. `cleared(h,16,0) variant tail` checks a single zero write to each node's offset field, preservation of links and advancement to the next suffix. The finite-list induction argument is part of the trusted translation.

[Allocator verification](../std/seal/specs/arena_alloc.spec.seal) checks the local `arena_alloc` implementation of `Arena.alloc`. It assumes an aligned current offset within capacity, and valid aligned backing storage when present. It checks the size guard, in-place success, null failure preserving the current pointer and offset, and the fresh chunk's link, capacity, offset and return range. `inline(new)` follows the resolved call into the actual chunk constructor, including its private frame. The checker follows explicitly named helpers down acyclic call paths up to eight levels deep. Each gets a private frame. The bundle records the exact address and code hash for every selected helper. An earlier proved summary takes priority. An absent helper needs no expansion when inlined by the compiler. `runtime(libc)` explicitly enables modeled `malloc` and `free` through recognized PLT jump slots. Allocation can fail or provide fresh, aligned, disjoint uninitialized storage of the requested length. Deallocation consumes a fresh base. The loader, runtime implementation, absence of leaks and behavior of other allocator methods are outside this result. [Reset](../std/seal/specs/arena_reset.spec.seal) checks the chain with a cursor inferred from a live value or a single pointer-width stack slot. The induction step restricts reads to the cursor and the next link and requires all other stack slots to stay unchanged. For a small finite loop, `unroll N` allows up to N header visits per path. Every continuation beyond the limit must be unreachable. See [class_index](../std/seal/specs/class_index.spec.seal).

Expect `method` equal to `vcgen`, the ordered `manifest` with addresses, bytes, instruction visits and check counts, and `calls` labeled `summary`, `inline` or `runtime`. Counts include checks simplified during generation. Each member reports `blocks`, successful `joins`, constant branch decisions in `pruned` and remaining obligations in `residual`. Use `let(name,load64(p,offset))` to label an entry word in diagnostic output. A symbolic failure provides the absolute `pc`, `obligation` and a `counterexample` array of names and lossless decimal strings. Auxiliary values can denote arbitrary loop states, memory words, allocation outcomes or call results. Structural errors can lack a witness. Inspect the failed member first.

Budgets per function include 1,572,864 visited instructions, a 1 MiB local frame, 2,048 symbolic word slots including reserved slots, 1,572,864 indexed circuit gates and 262,144 selector operations per batch of up to 64 remaining conditions. These are resource limits. Exhaustion leaves the claim unproved.

### Replaying the packet case study

Run `python3 scripts/test_seal_pktvault.py tmp/abyssc-current ./seal ../pktvault-seal` with the optional sibling checkout. The runner uses the two supplied ELFs, native `-O2` and `-O3` rebuilds, GCC `-O3` and a separate GCC scalar build. It reports unsupported vectorized loops separately. Each ELF needs its own proof. Optimizations can turn a call into a jump or inline body, spill a counter, split out a private helper or replace a scalar loop with an alias guard, a vector loop and a scalar tail. A contract describes behavior and cannot guarantee that every lowering is in the supported machine subset.

The [round trip](examples/pktvault/roundtrip.spec.seal) assumes capacity of at least 16 bytes, verifies exact encoder fields and establishes the validator's success preconditions at the call. It checks both valid and invalid encodings. [Routing](examples/pktvault/route.spec.seal) has six arguments and five regions, assumes a frame of at least 16 bytes, ring capacity 1 through 1024 and the declared ring and statistics invariants. It checks return bounds, monotone counters and successful sequence updates. Slot contents after a variable write remain opaque. These contracts do not specify every possible packet behavior.

### Replaying the Snake case study

With an existing sibling `snake-seal` project, run `python3 scripts/test_seal_snake.py tmp/abyssc-current seal ../snake-seal` after `./abyss b-seal`. The optional Linux runner checks the supplied `snake` ELF with its original `init`, `hit_wall` and `step_core` contracts. The same three files also run against native `-O0` and `-O2` builds. The `-O0` step checks all four distinct summary targets. The runner also checks `hit_wall` on GCC and the [two loop contracts](examples/snake/) against all four images. It never executes the game. Timings and peak process RSS depend on the machine. The standard test suite uses the self-contained portable fixtures.

### How binary verification works

For `fn`, the [worklist](cfg.a) schedules blocks in reverse postorder and defers back edges. Each assignment produces an immutable bitvector value. At a join, [guarded phi operations](phi.a) select live values and compatible fixed-offset scalar writes, including local spills initialized on both paths. Incompatible pointer histories, effects or stack states retain separate paths. A constant predicate drops the infeasible edge. This is symbolic SSA over a slot-based IR. There is no dependency on Keel, source metadata or the compiler register allocator.

The [slicer](slice.a) propagates facts under a path condition, projects assumptions to relevant symbolic words and sends each surviving obligation as a separate equation lane. Both the HOL goal builder and BDD reducer traverse the reachable gate cone. An over-strong projection that yields a spurious witness triggers a retry with the full guards. Precondition satisfiability requires a replayed input or BDD evidence. A failed projection never suffices to report a counterexample. A zero-node result can mean every obligation simplified in translation.

The original contract modes use their existing pipeline.

1. The [ELF reader](elf.a) reads a little-endian x86-64 `ET_EXEC` file up to 64 MiB. It requires a function of 1–65,536 bytes in the static symbol table. A unique local or global symbol works. `fn` also supports qualification by caller and proofs over all matching instances. An explicit inline target uses both name and call address. The executable section and a single read-only executable load segment must map its address to the same file offset.
2. For the original contracts the [decoder](x86.a) tracks individual register bits, including unknown upper bits, partial writes, 32-bit zero extension and flags. It accepts selected register and immediate encodings of `MOV`, `MOVZX`, `MOVSX`, `LEA`, `NOT`, `AND`, `OR`, `XOR`, shifts, `ADD`, `INC`, `SUB`, `CMP`, `SETcc` and `CMOVcc`. It explores both sides of supported forward conditional jumps, then combines their returns in a [selector circuit](circuit.a). Each path must reach `RET`. Unknown instructions, uninitialized reads, overlapping instructions, uncovered bytes, parity conditions, calls and cycles outside the supported loop shape fail verification. Buffer paths can use direct jumps to shared blocks that precede the jump in the file. Only `read`, `buffer` and `loop` permit explicit memory operands. The legacy path decoder budgets 256 visits plus 16 per code byte and limits branch nesting to 64. Ordinary contracts have an 8,192 gate limit.
3. For `pair` and `read`, the [contract](pair.a) builds its own circuit for arithmetic and comparison. For example, the decoder subtracts using complemented addition and the contract tracks borrow directly. Before running the solver, `Rules.statement` constructs the HOL goal from the raw circuit and the selected output lanes. Each lane uses its own universally free binary function so every bit can be projected independently.
4. The [BDD conversion](bdd.a) reduces each reachable selector using the variable order `x(w−1), y(w−1), …, x0, y0`. It constructs proofs only for reachable wires, shares equal branches and caches each distinct selector application together with its theorem. The kernel reuses unchanged terms and hypotheses. Its growing tables release obsolete storage while handles retain their owner and index. It stops after 32,768 distinct operations for scalar and read contracts, 65,536 for buffer and single-loop contracts, or 131,072 for two-direction `move` contracts. Some circuits require exponentially many nodes. Reaching the limit leaves the result unproved.
5. The [Shannon lemmas](shannon.a) justify splitting, merging and eliminating branches. The kernel chains the two conversions per output bit, combines the bit equalities, and checks the closed conclusion against the original goal. A matching pair of BDD handles alone cannot close a goal.

Require exit status zero, `mode: "binary"`, `ok: true` and the single proved goal `result`. Record the input paths, `symbol`, `contract`, virtual `address` and hexadecimal `bytes`. Recheck after relinking. For `pair`, `read`, `buffer` and `loop` require `method: "bdd"` and the intended `width`. The field `inputs` gives the size of the domain, 2 raised to `input_bits`. A 64-bit pair has 128 symbolic bits. No exhaustive input loop runs. `gates` counts circuit gates, `steps` counts distinct selector reductions and `nodes` counts allocated nonterminal decision nodes. Use an arbitrary-precision JSON reader for wide values.

On disagreement Seal follows a differing branch to a witness and replays that input through the circuit and a separate numeric interpretation of the contract. For a pair, read `counterexample.x`, `y`, `expected` and `actual`. With `ensures`, the last two are predicate values and `result` gives the returned word. The witness need not be the smallest possible pair. Specifying wrapping addition for `sat_add` fails at `(1,255)` with expected 0 and actual 255.

### Trust boundary

For `fn` the trusted computing base (TCB) includes ELF and PLT resolution, the ABI and new instruction semantics, object and stack modeling, the x86-to-IR lifter, dominators and liveness, guarded SSA and memory phi merges, call substitution, range and list rules, word identities, path specialization, projection, nonempty-domain checks and verification condition generation (VCGen). The kernel checks the resulting conditional circuit equations, the finite induction rule for numeric cuts and their conjunction. The correspondence between machine execution and those conditions remains trusted. Certificate replay removes proof scripts, path-fact discovery, witness search and recursive BDD search from the acceptance decision. The replay rules, hash implementation, manifest parser including layout expansion, arithmetic and range identities, slicing, original obligation generation and the checker executable remain trusted. The local HOL proofs cover Boolean schemas. Applying them to concrete wires, interpreting event records and connecting the control graph to the entry contract still require trust. Zero residual nodes give no independent HOL proof of machine execution. The checker shares this front end with the prover. No new kernel axiom or external solver is used. Record any `runtime(libc)` assumption alongside the result.

For `byte` and `pair` the claim covers the low `w` bits of `RAX` at return under the supplied register contract. For `byte` this means `DIL` to `AL`. For `pair`, `read`, `buffer`, `loop` and `fn` the theorem is conditional on three explicit laws of binary selection. Writing `m` for the selector and `T` and `F` for its two values, the laws are

```text
m T = (λa b. a)
m F = (λa b. b)
(λp v. p v) = (λp v. m v (p T) (p F))
```

The last law is Shannon expansion. The checker discharges these hypotheses into the statement using the equality encoding of implication. The result has no open assumptions or added axioms. The standard two-valued selector satisfies the laws. The kernel checks the conditional equality of the raw output terms. Neither correct enumeration nor correct BDD canonicalization is a premise of that equality.

The binding to hardware still depends on the ABI, the ELF reader, the decoder, instruction semantics, contract translation and the construction of the raw goal. The checker and kernel executables remain trusted. Loader behaviour, stack validity, callers, other functions, the complete program and compiler correctness remain outside the claim.

The implementation draws on HOL Light's proof-producing conversions in [equal.ml](https://github.com/jrh13/hol-light/blob/master/equal.ml) and [compute.ml](https://github.com/jrh13/hol-light/blob/master/compute.ml), bit recurrences `BIT_WORD_ADD_CLAUSES` and `BIT_WORD_SUB_CLAUSES` in [Library/words.ml](https://github.com/jrh13/hol-light/blob/master/Library/words.ml), and sharing by variable and children in [Library/bdd.ml](https://github.com/jrh13/hol-light/blob/master/Library/bdd.ml). The discharge step follows the conjunction and implication constructions in [bool.ml](https://github.com/jrh13/hol-light/blob/master/bool.ml). Seal uses its own selector encoding and x86 decoder.

## Verification and diagnostics

| Command | Input | Meaning of success |
| --- | --- | --- |
| `check FILE` | Variables, bindings and `theorem` declarations | All statements in this file were proved. |
| `goals SPEC` | Variables and `goal` declarations | The specification was read. Every entry still has `proved: false`. |
| `verify SPEC PROOF` | The same specification plus a separate file with `prove` declarations | Every goal in the specification was proved exactly once. |
| `prove ELF SPEC [PROOF] -o CERT` | ELF and function manifest | Generate replayable evidence at a fresh path. |
| `check ELF SPEC CERT` | Pinned inputs and evidence | Reconstruct the claim and check the trace without a script. |
| `bundle ACTION ELF` | Pod directory and linked image | Issue, replay or inspect the selected direct-call closure. |
| `binary ELF SPEC [PROOF]` | Linked executable, `byte`, `pair`, `read`, `buffer`, `loop` or `fn` contract and proof script | The extracted function meets the contract under the documented model. |

The proof file inherits the variables and types declared in the specification. Use `fn` and `:=` in the proof file for local abstractions. Each invocation starts fresh. Supply extra [tactic modules](#tactic-modules) explicitly on each invocation.

### Agent workflow for logical goals

1. Read the obligations with `seal goals SPEC --json`. Record the names and targets. Keep the original file fixed. The rendered targets include type annotations for display.
2. Run `seal verify SPEC PROOF --json` and repair the first diagnostic. A `?` placeholder always fails with `S400` and displays the goal. The checker may suggest a matching earlier theorem, reflexivity or beta reduction.
3. Accept only a successful `verify` process on the intended specification. Check exit status zero, `mode == "verify"` and `ok == true`. Match the returned goals against the original list and require `proved == true` for every entry. Treat missing output, timeouts and crashes as failures.

Seal stops at the first error. Read `file` first because verification can fail while reading either input. For failures inside proof functions, follow `trace` from the innermost call outwards.

| Code | What to inspect |
| --- | --- |
| `S302` | Compare `expected` and `actual` at the failing rule. For `trans`, align the two middle terms. |
| `S400` | Use `target` and `hint` to replace the hole and rerun the checker. |
| `S401` | The first outstanding hypothesis appears in `actual`. Derive it independently or discharge it. |
| `S402` | Compare the conclusion to the target, including the direction of equality and all free names. |
| `S406` | Supply the missing proof named in `goal`. |
| `S501` | Check the output bits or the operands and operations in the word expression. Check the width and decimal range. |
| `S502` | Check ELF type, symbol visibility, symbol size and segment mapping. |
| `S503` | Inspect the function at the reported byte offset. The model could not establish a result. |
| `S504` | Certificate validation or witness replay failed. Reject the result and retain the inputs for investigation. |
| `S505` | No input satisfies `requires`. Review the intended domain and word width. |
| `S507` | Check the exact input hashes, model, proof dependencies and trace length. Regenerate after any change. |
| `S506` | Check symbolic operand kinds and bit widths in custom loop invariants (`where` / `copied`). |

JSON diagnostics include a stable code, file, one-based line and byte column, zero-based byte offset, byte length, source line, goal, target, expected and actual values, hint and closure call trace. Human diagnostics go to standard error. JSON uses standard output. Exit status 1 reports a rejected input and 2 reports a command or file error.

## Limits and scope

A declaration such as `run: Byte -> Byte` introduces a variable of function type. It specifies no byte width, machine instructions or memory behaviour. Proving `run(x) = run(x)` would establish reflexivity for an arbitrary function. A claim about a binary needs a formal machine model and a checked link between that model and the particular executable.

Text files are limited to 64 KiB, identifiers to 64 bytes and syntax nesting to 64 levels. Evaluation also limits depth and charges a shared budget of 100,000 visits for expressions, terms and types. Use OS time and memory limits for hostile workloads. The kernel port, the binding between input and target, and the executable itself have not been formally verified.

Use `SEAL_SYMBOLIC_ONLY=1 ./abyss test-pods` to skip running linked proof subjects for differential comparisons. The compiler, checker, package manager and unit tests still run. The [memory suite](../../scripts/test_seal_memory.py) also checks images with execution permission removed.

Run `./abyss test-pods` for kernel, language and CLI tests. On Linux x86-64 the [binary suite](../../scripts/test_seal_binary.py) links each fixture through the native and C backends, checks the same proof against both executables, compares all byte inputs and selected wide boundary values with an independent reference, and exercises rejected inputs. See [the source attribution](LICENSE) for the HOL Light reference.
