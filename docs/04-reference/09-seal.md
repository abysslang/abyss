# Proving with Seal

Use Seal to prove equalities and check a proof against a fixed specification.

Save this proof as `identity.seal`.

```seal
x: A
theorem self : x = x by refl(x)
```

Run the [standalone checker](../../pods/seal/README.md#quick-start) with `seal` on your path.

```sh
seal check identity.seal
```

Seal reports `proved self`. The statement `x = x` is a boolean term. The expression `refl(x)` constructs a theorem proving it. The checker compares the theorem's conclusion with the statement and rejects any remaining assumptions.

## Give the proof author a fixed goal

When another person or an agent writes a proof, keep the requirements in a separate file. Save these declarations and goals as `chain-spec.seal`.

```seal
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
seal goals chain-spec.seal --json
```

Both entries have `proved: false`. The command successfully read the goals. They are still open.

## Reuse a proof inside another proof

Save the following as `chain-proof.seal`.

```seal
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
seal verify chain-spec.seal chain-proof.seal --json
```

Successful verification returns exit status zero, `mode: "verify"`, `ok: true` and `proved: true` for both named goals.

## Share tactics

```seal
import tactics

x: A
y: A
theorem reduce : lam(x,x)(y) = y by byReduction(lam(x,x)(y), y)
```

The [standard tactics](../../pods/seal/std/tactics.seal) are Seal functions. `lift(g)(p)` replaces the `under(g)(p)` definition above. For project functions, pass `--module helpers.seal` and start the proof with `import helpers`. Each module declares its own dependencies at the top and exports only functions. Keep imports out of the independent specification.

## Diagnose the first failed step

Try replacing `trans(left, sym(right))` with `trans(left, right)` and run the same command. Seal reports `S302` at `trans` in the proof of `align`. The `expected` field shows the shared term `g(f(y))` with type annotations. The `actual` field shows the lambda application at the start of `right`. Reverse that proof with `sym` and verify again.

While working, use `prove align by ?` to see the goal and a hint. Every hole fails with `S400`. Use the original specification for editable expressions because the JSON target includes type annotations for display.

## Discharge temporary assumptions

Save this independent example as `symmetry.seal`.

```seal
p: bool
q: bool
flip := fn(a, b) sym(assume(b = a))
theorem exchange : (p = q) = (q = p) by deduct(flip(p, q), flip(q, p))
```

```sh
seal check symmetry.seal
```

`flip(p, q)` proves `p = q` under the assumption `q = p`. The second call proves the converse. The rule `deduct` removes each conclusion from the opposite proof's assumptions. This leaves a theorem with no hypotheses. Using `assume(x = x)` alone in the first example would leave an open assumption and fail with `S401`.

## Prove a linked function

On Linux x86-64, save this program as `invert.a`. The `extern` declaration gives the function a stable symbol in the executable.

```zig
invert :: extern fn(x u8) u8 { ~x }

main :: fn() {
    for i in 256 { print(invert(i as u8)) }
}
```

Write an independent contract in `invert.spec.seal`. Read it from the most significant output bit to the least significant. `x0` denotes input bit 0, `n0` denotes its complement, and `one` and `zero` denote constants.

```text
byte invert = n7 n6 n5 n4 n3 n2 n1 n0
```

Save the following proof as `proof.seal`.

```seal
prove result by normalize(machine)
```

Compile the program and check the linked executable.

```sh
abyssc b --emit-obj --hosted -O2 invert.a invert.o
gcc -no-pie invert.o -o invert -lm -pthread
seal binary invert invert.spec.seal proof.seal --json
```

Seal finds the exported symbol, decodes its instructions into a term called `machine` and builds the goal `result` from the contract. The rule `normalize` proves equality with the term's beta normal form. All eight input bits are symbolic, so one proof covers all 256 possible bytes.

Check the process exit status, `mode: "binary"`, `ok: true` and `proved: true`. The report includes the entry address and function bytes. The claim covers the byte returned in `AL` from the input in `DIL`, assuming execution of the extracted bytes. The caller, linker, loader and other code remain outside this claim. An unsupported instruction stops verification with `S503`.

The [other examples](../../pods/seal/examples/bytes/) reuse the same proof for a shift and a combination of bit masks. See the [binary reference](../../pods/seal/README.md#linked-byte-functions) for the supported instructions and trust assumptions.

### Two inputs and a branch

Save this program as `saturate.a`. The sum wraps to a byte. A result smaller than `x` signals a carry, so the function returns 255.

```zig
sat_add :: extern fn(x, y u8) u8 {
    z := x + y
    if z < x 255 else z
}

main :: fn() { print(sat_add(250, 20)) }
```

Write the requirement independently in `sat_add.spec.seal`. The predicate `carry` uses the mathematical sum, `full` is 255 and `add` wraps modulo 256.

```text
pair sat_add = select(carry(x, y), full, add(x, y))
```

Reuse `proof.seal` from the previous example.

```sh
abyssc b --emit-obj --hosted -O2 saturate.a saturate.o
gcc -no-pie saturate.o -o saturate -lm -pthread
seal binary saturate sat_add.spec.seal proof.seal --json
```

Check for `method: "bdd"`, `input_bits: 16` and a proved `result`. The 65,536 input pairs are represented symbolically. Seal constructs an ordered binary decision diagram (BDD) and produces kernel theorems for the reductions. The existing `normalize(machine)` proof works for `pair` contracts.

To see a diagnostic, save `pair sat_add = add(x,y)` in a separate `wrapping.spec.seal` and check the same binary against it. Seal rejects the contract with `S402`. The `counterexample` field identifies an input where wrapping and saturation differ.

```json
{"x":1,"y":255,"expected":0,"actual":255}
```

The [pair contract reference](../../pods/seal/README.md#two-byte-inputs) also covers signed comparison, overflow, subtraction and bitwise operations. The [example contracts](../../pods/seal/examples/pairs/) share one proof.

### Prove a 64-bit result

Save this program as `sum.a`.

```zig
add64 :: extern fn(x, y u64) u64 { x + y }
main :: fn() { print(add64(40, 2)) }
```

Write `add64.spec.seal` and `sum.seal` as separate files.

```text
pair u64 add64 = add(x, y)
```

```seal
prove result by bdd(machine)
```

```sh
abyssc b --emit-obj --hosted -O2 sum.a sum.o
gcc -no-pie sum.o -o sum -lm -pthread
seal binary sum add64.spec.seal sum.seal --json
```

Here `add` wraps modulo 2^64. Check `width: 64`, `input_bits: 128` and `method: "bdd"`. The `inputs` field describes the whole domain. The `steps` field measures distinct symbolic operations. The checker only needs one concrete input to replay a counterexample.

The [word examples](../../pods/seal/examples/words/) cover `u16`, `u32` and `u64`. Decimal constants must fit the selected width. The kernel proves equality under three explicit [selector laws](../../pods/seal/README.md#trust-boundary). Extraction, decoding, ABI selection and translation into logic still need independent validation.

### Restrict a claim to valid inputs

For the same `sum` executable, save a second specification as `monotone.spec.seal`.

```text
pair u64 add64
requires eq(carry(x, y), zero)
ensures eq(lt(result, x), zero)
```

```sh
seal binary sum monotone.spec.seal sum.seal --json
```

This proves that the result is at least `x` whenever the sum fits. The `admitted` field gives a checked example satisfying `requires`. Contradictory inputs such as `lt(x,x)` fail with `S505`. To specify a precise output, use `requires` followed by `= expression` instead of `ensures`.

### Prove a byte read stays in bounds

Save this program as `reads.a`.

```abyss
read_next :: extern fn(p &u8, index u64) u8 { p[index + 1] }

main :: fn() {
    bytes: [2]u8 = .[41, 42]
    print(read_next(&bytes[0], 0))
}
```

Save the following independent contract as `read_next.spec.seal`. The caller supplies two initialized readable bytes at `p` in a valid region that does not wrap around the address space.

```text
read read_next length 2
requires lt(x, 1)
ensures and(eq(offset, add(x, 1)), eq(result, byte))
```

Reuse `sum.seal` from the previous example.

```sh
abyssc b --emit-obj --hosted -O2 reads.a reads.o
gcc -no-pie reads.o -o reads -lm -pthread
seal binary reads read_next.spec.seal sum.seal --json
```

`x` is the index. Seal tracks the pointer and reconstructs the load address from the linked instructions. Every `read` contract requires the unsigned offset to be below the declared length. The postcondition also checks that the function reads the next byte and returns its value for every possible byte.

Try `lt(x, 2)` in a separate test contract. The failing case has `x = 1` and `offset = 2`. Inspect the reported instruction at `address + read.pc`. Never execute an out-of-bounds example. The [five read examples](../../pods/seal/examples/reads/) include a masked index that is safe for every `u64` input. See the [read model](../../pods/seal/README.md#bounds-for-one-byte-read) for the limits of this result.

### Swap two bytes

The [buffer program](../../pods/seal/examples/buffers/buffers.a) exports this function.

```abyss
swap :: extern fn(p &u8, i, j u64) {
    temp := p[i]
    p[i] = p[j]
    p[j] = temp
}
```

```text
buffer swap length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y)), store(y, old(x))
```

Use `prove result by bdd(machine)`. The caller supplies 16 initialized, exclusively accessible writable bytes. Both sources refer to the entry state. Equal indices leave the entire buffer unchanged. Seal checks every access and the final value at an arbitrary offset, so a stray change elsewhere also fails. See [whole-buffer updates](../../pods/seal/README.md#whole-buffer-updates) for the build commands and model assumptions.

### Guard a copy

```text
buffer copy_if_less length 16 requires lt(y,16)
ensures when(lt(x,y),store(x,old(y)))
```

The branch copies byte `y` to byte `x` only when `x < y`. A value of `x` greater than 15 is allowed on the path that touches no memory. Bounds follow the actual paths in the executable. Removing a guard from the implementation can therefore invalidate a previously proved contract.

### Fill a variable number of bytes

```text
loop mem_set invariant prefix(r11) ensures fill(value)
```

Run the [native and GCC examples](../../pods/seal/README.md#scalar-fill-loops) with `prove result by bdd(machine)`. The native contract selects the counter in R11. The GCC example selects RAX. Inspect the final executable when choosing this register.

At each visit to the header the first `i` bytes must contain `value` and all remaining bytes must have their entry values. Seal checks initialization, the store bound, preservation at an arbitrary byte, strict progress with `i <= n` and the final contents on exit using finite `hol-u64` induction derived in the HOL kernel (`pods/seal/induction.a`). This covers symbolic 64-bit lengths under the caller’s region and stack assumptions. The loop shape check and instruction semantics remain trusted. A failing symbolic state can point to an insufficient invariant even if the state cannot occur at runtime.

### Custom invariants, `mem_copy`, and `mem_move`

Proof scripts for `loop` contracts automatically load `std/loops.seal` (`prefix` and `suffix`) and can define custom invariants `fn(i,n,q,old,value)` and optional counter constraints `fn(i,n)` using symbolic operations (`lt`, `le`, `eq`, `and`, `or`, `not`, `select`, `add`, `sub`, `xor`). The [transfer examples](../../pods/seal/examples/transfers/) verify both `std/mem.mem_copy` (disjoint regions) and `std/mem.mem_move` (overlapping forward and backward loops):

```text
loop mem_copy invariant copied(r11) where within ensures copy
loop copy_bytes invariant copied(rax) where within ensures copy returns dest
loop mem_move invariant prefix(r11),suffix(r11) ensures move
loop move_bytes invariant prefix(rax),suffix(rdx) ensures move returns dest
```

`copy` adds a `read` bounds obligation. `move` checks both directions (variant `n - i` forward, `i` backward) and adds an `overlap` obligation proving that earlier stores do not overwrite unread source bytes. `returns dest` additionally requires returning `dest` in `RAX`. See [custom loop invariants and two-region transfers](../../pods/seal/README.md#custom-loop-invariants-and-two-region-transfers) for limits and diagnostics (`S506`).

## Verify calls in one linked image

Build the [function examples](../../pods/seal/examples/functions/) from the repository root on Linux x86-64.

```sh
./abyss b-seal
d=pods/seal/examples/functions
ABYSS_DEV="$PWD" ./tmp/abyssc-current b -O2 --emit-obj --hosted "$d/functions.a" tmp/functions.o
bash scripts/link_object.sh tmp/functions.o -o tmp/functions
./seal binary tmp/functions "$d/mem_zero.spec.seal" pods/seal/examples/words/proof.seal --json
```

The manifest declares the callee first. Its proof covers a symbolic 64-bit length and a byte value. The next function has to provide the same destination, a zero value and the requested count at the call site.

```text
fn mem_set(d:ptr, value:u8, n:u64)
region(d,n) modifies(d,0,n)
invariant i fill(d,value,n) variant sub(n,i)
ensures fill(d,value,n)

fn mem_zero(d:ptr, n:u64)
region(d,n) modifies(d,0,n)
ensures fill(d,0,n)
```

Use `prove result by bdd(machine)`. Require a successful exit, `ok` true and one proved `result`. Inspect the entries in `manifest` and require a `summary` call to `mem_set` at its verified address. The counter `i` is local to the invariant. Seal discovers the loop header by dominance, computes live values and locates the counter in a compared value, a stack spill or a rotated indexed operand. Recheck each final executable. Explicit offsets and register lists remain supported for build-specific contracts.

The [portable fixtures](../../pods/seal/examples/portable/) include simultaneous writes, search, a scalar call in the loop and unsigned `mul`, `div` and `rem`. Require a nonzero divisor. The checker also checks machine quotient overflow. Use `let(previous,load64(cell,0))` to name entry values in failure reports.

```text
fn paired(xs:ptr, ys:ptr, n:u64, x:u64, y:u64) -> u8
region(xs,n) region(ys,n) disjoint(xs,ys)
invariant i contains(xs,ys,n,x,y) variant sub(n,i)
ensures contains(xs,ys,n,x,y)
```

This search must find both bytes at the same index. For a procedure writing two buffers, use `invariant i fill(xs,0,n), fill(ys,0,n) variant sub(n,i)` with separate `modifies` and `ensures` clauses. Use [the Snake runner](../../pods/seal/README.md#replaying-the-snake-case-study) to compare the same loop specifications across builds. The supported shapes exclude nested cuts and general memory-mutating calls in the induction step.

The two calls in [advance_twice](../../pods/seal/examples/functions/advance_twice.spec.seal) demonstrate a precondition established by the previous call's memory postcondition.

Try [transfer](../../pods/seal/examples/functions/transfer.spec.seal) for six arguments, separate regions, field widths and `old`. [mem_eq](../../pods/seal/examples/functions/mem_eq.spec.seal) proves an early false return at a mismatch. [passes](../../pods/seal/examples/functions/passes.spec.seal) has two sequential loop cuts. Use the [contract reference](../../pods/seal/README.md#function-manifests) for frame rules, supported instructions and budgets.

[arena_alloc](../../pods/std/seal/specs/arena_alloc.spec.seal) and [arena_reset](../../pods/std/seal/specs/arena_reset.spec.seal) select the actual allocator methods in this executable. Allocation assumes a valid arena and aligned offset within capacity. The current chunk may be absent. The checker executes the linked chunk constructor via `inline(new)`. `runtime(libc)` explicitly assumes allocation failure or fresh aligned storage and valid deallocation behavior. Reset requires a finite acyclic list of disjoint nodes and follows the next pointer on each step. The cursor may live in a register or in a single stack slot. The checker only accepts a full-width pointer reload for a spilled cursor.

Use `inline(helper)` for each direct helper that must be expanded to check the contract. The call site selects the linked address even if the helper has multiple specializations. The checker rejects recursive expansion and depth above eight. An existing proved summary takes precedence. The same contract can cover an optimized image where those direct calls have disappeared. Each image still needs its own certificate.

For a failure, locate the reported virtual `pc` in the image. `call_pre` points to the caller's state, `frame` to a write permission, `abi_callee_saved` to a lost register and `variant` to a step that can fail to decrease. Parse `counterexample` values as unsigned decimal strings. They describe a symbolic state, which may be an arbitrary loop iteration. Preserve the specification when diagnosing a failing executable.

### Produce and replay a certificate

After linking the `tmp/functions` example, run the following with a new output file.

```sh
spec=pods/seal/examples/functions/mem_zero.spec.seal
./seal prove tmp/functions "$spec" -o tmp/mem_zero.vc --json
./seal check tmp/functions "$spec" tmp/mem_zero.vc --json
```

`prove` works on `fn` manifests. The proof script is optional, as in `binary`. Provide it before `-o` for custom tactics. The second command takes just the executable, independent specification and evidence. It does not evaluate the author's script. Require status zero, `mode` equal to `check`, `format` equal to `SEALVC05` and a proved `result`. Verify the input hashes against your own files. SHA-256 covers all ELF and specification bytes including whitespace and runtime clauses. The versioned model and trace are bound as well. A different ELF needs a new certificate even if only metadata changed. `S507` means the binding or evidence failed. Hashes provide integrity, with no identity guarantee. Pin the verifier and required contract independently.

### Verify a dependency closure

See [Verifying a pod with Seal](08-pods-and-testing.md#verifying-a-pod-with-seal) to package contracts with an Abyss library. Other build systems can use `seal bundle prove ELF --entry NAME --library POD DIR --json` and the matching `seal bundle check`. Here `DIR` is a dependency's `seal/` directory. The working directory holds `seal/specs/` and optionally `seal/proofs/`. The checker resolves unique direct targets, builds a dependency-first manifest and verifies all selected bodies against the final executable. Its JSON lists `proved`, `assumed`, `unproved` and `stale` rows. An unresolved call, missing contract, recursive cycle or ambiguous symbol prevents acceptance. Only modeled libc imports can become assumed edges.

The canonical lock binds the selected entry, model, ELF, merged contract, individual function bytes, provider, spec and script hashes, assumptions, call edges and aggregate certificate. A check compares the exact lock contents and replays the evidence without running tactics. The lock and cache are replaceable files. Require a reviewed entry, exact deployed image, independent specification and approved assumption list. In particular, pin the set of roots when using discovery so deleting a specification cannot silently reduce required coverage.

### Write a readable contract

```text
layout Ring { head:u64, count:u64, cap:u64 }

fn ring_init(r:Ring, cap:u64)
region(r,0x18)
modifies(r,0,0x18)
ensures r.head == 0 and r.count == 0 and r.cap == cap
```

Fields are naturally aligned unsigned integers. The layout determines offsets, so compare it to the ABI you intended. `r.cap` here reads eight little-endian bytes at offset 16. Prefix and infix expressions can be mixed. Use `=>` for implication, `and` and `or` for guarded predicates, and `&` and `|` for bit operations. Use parentheses around comparisons after `not`. Use `--` for a line comment. See [the full precedence table and semantics](../../pods/seal/README.md#writing-a-contract).

```text
fn accumulate(buf:ptr, n:u64) -> u64
region(buf,n)
invariant i fold(buf,n,0,acc * 31 + byte) variant n - i
ensures fold(buf,n,0,acc * 31 + byte)
```

Here `acc` is the accumulator before a step, `byte` is the input at the current index and 0 is the seed. The checker verifies the step, the returned accumulator and the empty case. [The byte transform](../../pods/seal/examples/portable/transform.spec.seal) uses `map(dst,src,n,byte ^ key)` with disjoint regions. [Packet routing](../../pods/seal/examples/pktvault/route.spec.seal) uses a variable write range. Its bounds and frame are checked and the target remains opaque after the call. [The round trip](../../pods/seal/examples/pktvault/roundtrip.spec.seal) passes a bounded local object and verifies encoder and validator contracts separately.

High optimization can change the proof problem. A direct call may become inline code, a jump to a fragment, or a call to a local stack-independent leaf. A loop might use an advancing pointer, vector operations and a scalar tail. Check each release ELF and inspect `calls` and `manifest`. Seal supports selected zero-vector stores and `rep stosb`. General SIMD loops with runtime alias checks may still fail. A passing scalar rebuild covers that rebuild alone.

### Share memory and compose loop results

Use `region(p,n) alias(view,p) readonly(p)` for two arguments that denote the same read-only object. Declare `p` before `view` in the argument list. A second region for `view` or any write grant through either name is invalid. Independent regions are separated by a caller premise. Summarized calls must preserve this identity and fit the caller's write frame. These object permissions cover exact aliases and bounded writes. They do not describe overlapping subobjects or arbitrary graphs.

The [slab and WAL examples](../../pods/seal/examples/slabwal/) combine disjoint metadata writes, a scan with stores before early return and an accumulator passed across calls. A single `fill`, `map` or `fold` postcondition can supply the cut for a matching inlined loop. For scalar scans, writes on a continuation still require an effect invariant. A pure `u64` callee can establish `fold(raw,n,0,acc * 31 + byte)` once. The caller can use that expression inside `ensures`. A shared symbolic result requires the same closed rule, seed, length, object and memory version. A zero length returns the seed. General fold results cannot serve as input premises.

### Trust boundary for function proofs

The HOL kernel checks the conditional selector equations and their conjunction. Numeric cuts also carry the finite HOL induction rule. The TCB includes the manifest and verification condition generator (VCGen), the x86-64 lifter into Seal’s internal bitvector IR, dominators, liveness, guarded SSA and memory phi joins, call handling, ABI, stack and object modeling, ELF mappings and runtime import resolution. Arithmetic rewrites, projection, memory effects and the relationship between the generated conditions and the input remain trusted. Certificate replay compares typed instruction, branch, memory, merge, call and gate records, checks selected x86 encodings and scalar updates, verifies propagation and bound steps and checks domain and selector evidence. The kernel also derives the local Boolean rules for selector rewrites, addition, subtraction and comparisons. When the circuit distributes equality or unsigned order over either operand of a conditional word, replay records the selector and checks the corresponding bit-level laws. Regenerate evidence and locks from earlier event formats for `ir-events-v2`. Inspect `events`, `decoded_rules`, `checked_updates` and `local_lemmas` for coverage. The hardware interpretation of these steps, binding of rules to wires, closure discovery and artifact selection remain trusted. This removes the proof script and search strategies from the acceptance decision. The replay rules, hash implementation, layout expansion and shared translation still belong to the TCB. The proof covers the remaining equations. Inspect `residual`, `joins` and `pruned` in each manifest entry. A zero residual node count can still include HOL proofs of local equations. It does not imply a machine-level HOL theorem. The compiler backend supplies no proof facts. Machine semantics still depend on the target. The connection to execution, prefix reasoning and finite-list traversal remain trusted. Keep the assumptions about the caller, loader, backing storage and libc with the result. A successful check covers the selected functions under those assumptions. It gives no general guarantee about the compiler, system allocator, GC or complete program.

### Verify every linked instance

A generic can produce several local functions with the same symbol. The `instances` modifier requires one shared ABI contract to hold at every matching address. Here is the [vector example](../../pods/seal/examples/grove/vector.spec.seal).

```text
layout Vector { data:u64, len:u64, cap:u64 }
fn is_empty(v:Vector) -> u8 instances
region(v,24) readonly(v)
ensures result == select(v.len == 0,1,0)
```

On the unoptimized [Grove program](../../pods/seal/examples/grove/main.a) this checks both the traversal vector and the collector worklist. Each body receives fresh verification conditions and loop cuts. The package lock lists addresses and hashes for multiple bodies. A missing family, ambiguous address or failed member rejects the group. The limit is 128 members per name and 512 functions per manifest. A plain `fn` still requires a unique symbol.

Match ABI and layout independently. Every matching name is included, even one from an unrelated module. A unique local function works without an `extern` declaration. Keep the executable symbol table. For colliding names, select a body through a direct call.

```text
fn value(n:u64) -> u64 from left
ensures result == n + 1
```

`from main/main/left` starts at the hosted entry and walks two call edges to `left` and then the edge to `value`. For the closed checker the equivalent selection is `--entry main/main/left/value`. A qualification path may contain up to 16 components. Missing or ambiguous direct targets fail. Inlining can remove the boundary. In that case check the caller. A selected function is a narrower scope than the hosted entry.

For small scalar loops use `unroll N` in place of invariants. Each path gets 1 to 128 total loop-header visits. The next visit creates an obligation that the path is impossible. A short budget rejects a reachable continuation with `unroll_limit`. The [size-class contract](../../pods/std/seal/specs/class_index.spec.seal) needs six visits for the full small allocation range. Five fails for size 4097. An explicit `ud2` also requires a proof of unreachability.

## Check a closed executable

Use the Linux x86-64 native build with symbols. In a project directory run

```sh
sonar seal prove --heap --json
sonar seal check --heap --json
```

For an existing non-PIE image, use `seal bundle prove ./app --heap --json` and `seal bundle check ./app --heap --json`. Replace `--heap` with `--memory` for a program without managed pools. These profiles have a fixed property. They do not consume user-written contracts, scripts, external summaries or assumed library calls. See [Sonar profile selection](08-pods-and-testing.md#verifying-a-pod-with-seal) for defaults.

| Field | Acceptance rule |
| --- | --- |
| `mode`, `ok`, `replayed` | Require `check`, true, true and exit status zero. |
| `end_to_end` | Require true for coverage from global hosted `main` to return along all modeled paths. An alternate symbol, an ordinary contract bundle, `status` or `prove` leaves this false. |
| `profile`, `property` | Require the property for the selected profile. The `memory` profile checks `frame_and_static_memory_safety`. `object_safety` remains false for arbitrary subobjects in a frame. |
| `heap_checked` | Require true for the explicit-root protocol in addition to the checks above. |
| `elf_sha256`, `assumptions` | Match the intended release artifact and approved environment. Pin the checker and policy outside the proof author's workspace. |

The checker resolves every direct call by address. It executes a bounded abstract machine starting with unknown input registers, distinct saved values and a symbolic stack base. It explores both branches of an unresolved condition. Infeasible combinations can produce conservative rejections. An unknown address, an unsupported instruction or a reachable trap fails verification. A successful result requires all explored paths to return with the SysV stack and saved registers restored. The verifier never executes the target as part of proof checking.

Every load, store and repeated byte transfer must stay inside its owning live stack frame or a selected writable ELF data object. Return slots are protected. Stack storage starts uninitialized on reservation. Initial static values are opaque. The profile assumes a mapped, immutable executable image, disjoint static storage below 4 GiB, a private 128 KiB stack above 4 GiB and below the signed 64-bit limit, SysV entry alignment, a clear direction flag and no asynchronous interference. It excludes process startup, the runtime after return, indirect calls, imported functions, the red zone, arbitrary pointers supplied by the environment and general heap allocations.

### Check the pool protocol

The [explicit-root pool](05-allocators-and-mem.md#fixed-storage-with-explicit-roots) uses the following direct-call protocol. The verifier still checks the bodies of all three operations.

| Symbol | Observations |
| --- | --- |
| `gc_pool_open` | Handle, payload base, stride, capacity, address of the survivor bitmap pointer and atomic flag. The backing slots start zeroed and the bitmap empty. |
| `gc_pool_create` | A zeroed, unique slot with a fresh generation, or null when full. |
| `gc_pool_collect` | Handle, explicit root array and count. The observed bitmap must equal the reachable slots and the returned count must equal the number reclaimed. |

Every path must register a pool and exercise allocation followed by collection in each registered pool. Pointer copies retain their generation. A stale pointer does not become valid when its address is reused. Aligned words can point into an object's interior. The monitor walks reachable words, skips atomic payloads and rejects ambiguous edges. Nonpointer payload words in scanned objects are limited to known small scalars or unambiguous addresses. The monitor checks live payload preservation and rejects cross-pool references. It relies on the protocol names, descriptor values, atomic classification and explicit root convention. Disappearing protocol boundaries can cause rejection after optimization. Verify each final ELF separately.

The HOL rules check ground byte bounds and finite graph facts. Root membership and edge implications supply the premises for each survivor. The kernel discharges the path to each marked slot, so an isolated cycle cannot justify itself. The recorded roots and traversed edges must also agree with the reported set. The [graph fixture](../../pods/seal/examples/grove/graphs.a) exercises all 64 choices of directed edges and roots on two slots. These are finite claims about extracted graphs. They do not prove the collector for arbitrary heaps.

### Dynamic memory and GC

Run the following commands in [Canopy](../../pods/seal/examples/canopy/), or in a copy of that directory.

```sh
sonar seal prove --json
sonar seal check --json
```

The example uses a fixed input of 512 nodes. Per modeled path it requests 1,538 managed allocations. One threshold collection and three explicit collections reclaim 1,537 objects. The final live list buffer is released at heap destruction. The program checks values after collection, clears the list, reads through a pinned pair and checks that the next collection after release reclaims both nodes. It compares its checksum with the result of a separate index using an arena, map, set and list. A change to this input or algorithm needs a new check.

For an existing image run `seal bundle prove ELF --gc --library std /path/to/abyss/pods/std/seal --json` in the pod. Use the same arguments with `check` for independent replay.

| Profile | Property | Additional requirements |
| --- | --- | --- |
| `dynamic` | `dynamic_memory_safety` | Every tracked block must be released before entry return. |
| `gc` | `dynamic_memory_and_explicit_reachability` | Every path must collect a populated dynamic heap with explicit roots and release all storage. |
| `process` | `managed_process_memory` | Every path must allocate on a managed heap. A run with zero collections is valid. |
| `conservative` | `dynamic_memory_and_conservative_reachability` | Every path must collect a populated dynamic heap using native root capture. Require `heap_checked` on replay. |

The checker follows the actual linked bodies. Each successful positive-size `malloc` or `realloc` returns a fresh identity for disjoint aligned storage above 64 KiB and below the stack. A resize preserves the shared byte prefix and invalidates the old identity even if the numeric address is reused. Reading an uninitialized byte, accessing a released allocation, freeing a non-base pointer or leaking a block fails. Only recognized libc imports are modeled. Allocation failure, loader behavior, the libc implementation, concurrent mutation and arbitrary address arithmetic remain outside the dynamic claim.

The arena monitor assigns generations at `arena_alloc` and `arena_resize` and invalidates them on `arena_reset`. The collector monitor observes `gc_allocate`, `gc_resize`, `gc_retire`, `gc_pin` and `gc_trace`. It checks slot bounds, zeroing, span metadata, generations, interior edges, roots and the exact bitmap rotation, including discarded objects. `GC.with_roots` lets threshold-triggered collection borrow explicit roots. Each cycle independently reconstructs reachable objects, checks the linked sweep and discharges finite graph obligations using HOL. Atomic payloads are skipped. An explicit root or a word in a traced object needs a live managed address or a scalar up to 65535. This supports a single stable heap, small span sets and dedicated large allocations. Address-dependent page hashing beyond the small span registry, ambient root discovery and arbitrary finalizers have no general proof here.

The monitor records the expected reference count of each live pinned generation independently of the heap’s own pin table. Pinning an interior address retains the entire allocation. Each collection adds one graph root per pinned object and checks its transitive edges. `pinned_roots` counts these roots across cycles and paths, regardless of multiple pins on a single object. The last `unpin` removes that protection. A growing resize of a pinned allocation leaves the old allocation pinned. A shrinking resize preserves its pins on the new generation. Use the returned pointer after a shrink. The model requires a live managed address for these operations.

An optional `seal/uses` adds symbolic proofs against the same ELF and records their providers, inline bodies, assumptions and hashes. The verifier still walks the actual program calls. `instances` covers each emitted specialization matching the shared contract. A symbolic guarantee such as nonzero allocation size has a narrower meaning than full correctness of the container. Always review the exact `ensures` clauses, root set and expected entry. Changing the selection or a contract invalidates the certificate. Removing a requirement and issuing a new certificate changes the claim. Pin these inputs independently.

Keep the selected `seal/dynamic.lock`, `seal/gc.lock`, `seal/process.lock` or `seal/conservative.lock`. Regenerate dynamic evidence for `seal/closed/3`. Replay recomputes instructions and memory effects. The compact transcript records calls, forks, allocations, graph facts, bounds and selected function evidence. It omits per-instruction and per-access events for the closed dynamic walk. The trusted code includes the allocator model, protocol boundaries and layout, abstract pointer comparisons, root completeness, graph extraction and the symbolic VC generator. Protocol names cannot authenticate a library. Pin the source of the expected standard library and the final ELF. The checker has no kernel theorem relating the entire abstract executor to physical x86 execution.

Dynamic budgets allow 12 million execution steps, 64 MiB traffic, 4 MiB per allocation and 8 MiB cumulative requested bytes. There are at most 8192 managed generations per path and 4096 root words per collection. The combined graphs have separate limits of 16384 vertices and 16384 edges. Counts sum across explored paths, including both directions of address-dependent copies. `peak_bytes` is peak modeled live libc storage. A passing check covers the selected binary, modeled paths and property from hosted `main` to return. It does not imply correctness for other input sizes, arbitrary subobjects, unlinked specializations or all GC clients.

### Native conservative capture

[Ledger](../../pods/seal/examples/ledger/main.a) settles two batches of transactions with a managed map, list, set and linked history. Each batch builds a page buffer at the default collection threshold. Run the following in a copy of the [pod](../../pods/seal/examples/ledger/).

```sh
sonar seal prove --json
sonar seal check --json
```

The [policy](../../pods/seal/examples/ledger/pod.json) selects `conservative`. The optional [contract list](../../pods/seal/examples/ledger/seal/uses) adds five separate checks on linked standard library functions. The program itself provides no roots, pinning or proof annotations. A hosted Linux x86-64 Keel executable with its local symbols can also be checked directly with `seal bundle prove ELF --conservative` and `seal bundle check ELF --conservative`. Supply the same libraries and contract selection on both runs.

For a program that simply calls `gc.box(100)` on a global `gc := cmpt GC.new()`, select `process`. It checks managed allocation through return even when the program never reaches the threshold. Only `conservative` requires a populated native collection. The two profiles require the hosted `main` entry with `argc = 1` and a non-heap argument vector. Either profile accepts storage retained until process exit only when the verifier identifies collector storage reachable through raw allocation bases from the global heap. `process_retained` counts these live blocks. Unrelated allocations and local heaps still need cleanup.

The [root monitor](../../pods/seal/roots.a) and [machine](../../pods/seal/stack.a) perform the following checks.

1. Cross-check the linked writable image, global objects, stack anchor and terminated range table. The image must fit 64 KiB with at most 62 globals. The model assumes a fixed data image below all managed allocations.
2. Snapshot the 13 register values, active stack up to the hosted frame pointer, return addresses and globals before executing `abyss_gc_read_roots`. Keep physical stack bytes across frame reuse while enforcing initialization for ordinary program loads. Treat stack scratch space touched by external allocation calls as indeterminate.
3. Execute both native scanner bodies. Check register order, range boundaries, word reads, byte tails, output order and the full count. Only the nested scan helper may advance the private `r12` counter. An undersized buffer requires another capture. Verify the complete vector again at `gc_trace`.
4. Resolve physical interior words against allocated slots. A stale stack copy can retain a current occupant without giving the program permission to dereference its old generation. Independently build the reachable set, compare the actual mark bitmaps and reclaimed count, then discharge the finite implications in HOL. A balanced conjunction shares edge premises across the proof.

`captures` counts complete vectors consumed by traces. `retries` counts short attempts. `register_words`, `stack_words` and `global_words` count completed snapshots. The corresponding hit counts include duplicates. `batched_bytes` counts bytes handled by the checked fill-loop summary. It recognizes a decoded byte store, unit increment and unsigned back edge with a register or stack counter. The verifier checks the entire destination extent and resumes at the final comparison. This trusted optimization changes `steps`, which measures model transitions.

**Inspect `requires_root_exclusions` on every check.** When true, the result assumes the reported ambiguous words do not fall inside managed spans at capture. `saved_words` counts incoming saved register copies, `opaque_words` counts other host register values, `padding_words` counts indeterminate stack words and `numeric_candidates` counts unresolved numeric candidates. These counts include retries. They count occurrences, including repeated copies of one value. A real accidental match can change retention, scheduling and subsequent allocations. Reject such a certificate if the application needs a guarantee for every possible host bit pattern. Unresolved instruction results, torn managed pointers and unsupported layouts fail verification.

The capture protocol, image checks, stack model, loop summary, ownership reconstruction and mapping from words to graph edges remain trusted. HOL checks bounded arithmetic and graph claims. The result covers the selected binary and the reported assumptions. It leaves arbitrary heap sizes, the general page-map path, callback finalizers, allocation failures, other calling conventions and general collector correctness open.

### Replay limits and trust

The certificate binds the ELF, model, profile and entry. Keep the corresponding `seal/memory.lock` or `seal/heap.lock` and local `.abyss/seal-cache/*.vc` together. Replay regenerates the execution, path choices, memory events and kernel obligations. The lock and the exact evidence must match. Counters aggregate all explored paths. The number of distinct byte bounds can be much smaller than the access count.

The limits include 500,000 instructions total, 256 paths, 128 unknown choices per path, 128 frames, 512 called bodies, 16 MiB of memory traffic, 8192 distinct bounds, 16,384 graph vertices and edges each, and 32,768 graph-premise checks. Exhaustion is a rejection. `S610` reports the failed obligation, symbol, PC, call stack, branch choices, a repair hint and, where available, the latest memory access. A stack address in diagnostics is relative to the modeled stack region. Unknown branch choices describe an abstract path and need not be a concrete input.

The trusted code includes ELF resolution, x86 decoding and semantics, path enumeration, stack and pointer tags, generation tracking, graph extraction, construction of the HOL propositions and their connection to machine events, hashes, replay, and the HOL kernel. There is no axiom for a GC operation. Arbitrary host root values, system allocator internals, finalization and arbitrary source-level lifetimes require more modeling. Passing the closed profile does not certify functional intent, address every form of undefined behavior or prove a general theorem about native execution.

## What verification establishes

Seal evaluates proof functions in a separate process. Their work adds no runtime cost to an Abyss program. Each run starts with a fresh kernel. It accepts a theorem only when all assumptions have been discharged and the conclusion matches the goal up to renaming bound variables.

`check FILE` verifies statements in the author's own file. For an independent result, pin the checker and specification separately, run `verify` and confirm every expected goal. Choosing the name `Byte` for a type variable supplies no arithmetic or memory semantics. Use `binary` to connect a `byte`, `pair`, `read`, `buffer`, `loop` or `fn` contract to the selected function in a linked ELF file.

See the [Seal reference](../../pods/seal/README.md#rules) for the full rule list, file limits and diagnostic fields.

---

[← Previous: Pods & Testing](08-pods-and-testing.md) | [Back to Table of Contents →](../README.md)
