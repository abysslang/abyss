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

`prove` works on `fn` manifests. The proof script is optional, as in `binary`. Provide it before `-o` for custom tactics. The second command takes just the executable, independent specification and evidence. It does not evaluate the author's script. Require status zero, `mode` equal to `check`, `format` equal to `SEALVC06` and a proved `result`. Verify the input hashes against your own files. SHA-256 covers all ELF and specification bytes including whitespace and runtime clauses. The versioned model and trace are bound as well. A different ELF needs a new certificate even if only metadata changed. `S507` means the binding or evidence failed. Hashes provide integrity, with no identity guarantee. Pin the verifier and required contract independently.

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

The HOL kernel checks the conditional selector equations and their conjunction. Numeric cuts also carry the finite HOL induction rule. The TCB includes the manifest and verification condition generator (VCGen), the x86-64 lifter into Seal’s internal bitvector IR, dominators, liveness, guarded SSA and memory phi joins, call handling, ABI, stack and object modeling, ELF mappings and runtime import resolution. Arithmetic rewrites, projection, memory effects and the relationship between the generated conditions and the input remain trusted. Certificate replay compares typed instruction, branch, memory, merge, call and gate records, checks selected x86 encodings and scalar updates, verifies propagation and bound steps and checks domain and selector evidence. The kernel also derives the local Boolean rules for selector rewrites, addition, subtraction and comparisons. When the circuit distributes equality or unsigned order over either operand of a conditional word, replay records the selector and checks the corresponding bit-level laws. Regenerate evidence and locks from earlier event formats for `ir-events-v5`. Inspect `events`, `decoded_rules`, `checked_updates` and `local_lemmas` for coverage. The hardware interpretation of these steps, binding of rules to wires, closure discovery and artifact selection remain trusted. This removes the proof script and search strategies from the acceptance decision. The replay rules, hash implementation, layout expansion and shared translation still belong to the TCB. The proof covers the remaining equations. Inspect `residual`, `joins` and `pruned` in each manifest entry. A zero residual node count can still include HOL proofs of local equations. It does not imply a machine-level HOL theorem. The compiler backend supplies no proof facts. Machine semantics still depend on the target. The connection to execution, prefix reasoning and finite-list traversal remain trusted. Keep the assumptions about the caller, loader, backing storage and libc with the result. A successful check covers the selected functions under those assumptions. It gives no general guarantee about the compiler, system allocator, GC or complete program.

### Verify every linked instance

A generic can produce several local functions with the same symbol. The `instances` modifier requires one shared ABI contract to hold at every matching address. Here is the [vector example](../../pods/seal/examples/grove/vector.spec.seal).

```text
layout List { receiver:u64, table:u64, data:u64, len:u64, cap:u64 }
fn is_empty(v:List) -> u8 instances
region(v,40) readonly(v)
ensures result == select(v.len == 0,1,0)
```

On the unoptimized [Grove program](../../pods/seal/examples/grove/main.a) this checks both the traversal vector and the collector worklist. Each body receives fresh verification conditions and loop cuts. The package lock lists addresses and hashes for multiple bodies. A missing family, ambiguous address or failed member rejects the group. The limit is 128 members per name and 512 functions per manifest. A plain `fn` still requires a unique symbol.

Match ABI and layout independently. Every matching name is included, even one from an unrelated module. A unique local function works without an `extern` declaration. Keep the executable symbol table. For colliding names, select a body through a direct call.

```text
fn value(n:u64) -> u64 from left
ensures result == n + 1
```

`from main/main/left` starts at the hosted entry and walks two call edges to `left` and then the edge to `value`. A qualification path may contain up to 16 components. Missing or ambiguous direct targets fail. Inlining can remove the boundary. In that case check the caller. A selected function is a narrower scope than the hosted entry.

For small scalar loops use `unroll N` in place of invariants. Each path gets 1 to 128 total loop-header visits. The next visit creates an obligation that the path is impossible. A short budget rejects a reachable continuation with `unroll_limit`. The [size-class contract](../../pods/std/seal/specs/class_index.spec.seal) needs six visits for the full small allocation range. Five fails for size 4097. An explicit `ud2` also requires a proof of unreachability.

### Verify dispatch through an interface

Abyss stores a receiver and a table pointer in `Dyn(I)`. The [dispatch example](../../pods/seal/examples/dispatch/main.a) uses two interfaces. Seal follows the linked table initializer, loads and stores. The application needs no declarations for the methods. For `List(T)` the allocator occupies the first 16 bytes. A pointer-free element uses the atomic half of the table. The outer list in `List(List(i32))` uses the general half because each row contains pointers.

For an isolated function the table can be an input. The [arena contract](../../pods/std/seal/specs/arena_alloc.spec.seal) includes these entry conditions for the OS allocator.

```text
region(a,32)
link(a,8,ops,64) readonly(ops)
slot(ops,0,alloc,malloc) slot(ops,16,free,free)
requires not null(ops)
```

Each `slot` specifies an eight-byte linked function address. Use the optional last name to distinguish same-named methods by a direct dependency. The method must resolve uniquely. These preconditions restrict this theorem to matching tables. The machine checks the chosen bodies, including the allocation failure and cleanup paths under `runtime(libc)`. A caller with an arbitrary custom allocator needs its own verified implementation.

The supported x86-64 calls are `call r64` and `call [base + index*scale + displacement]` with optional index and displacement. Each possible target must be covered on the current path and use a verified summary or a checked body. Use `dispatches` to audit call sites. The lock may list a larger set of candidate bodies. An unsupported address, missing load or open target set blocks verification. The [dispatch rules](../../pods/seal/README.md#virtual-calls) and the connection between the ELF and the symbolic conditions still require trust.

## Check a closed executable

[Harbor](../../pods/seal/examples/harbor/main.a) generates a million samples in a `List(u8)`, computes a histogram in an arena and boxes a report in a global GC heap. The pod needs no proof annotations, exported wrappers or specification files. From the pod directory run these commands.

```sh
sonar seal prove --json
sonar seal check --json
sonar seal status --json
```

For an existing, unstripped Linux SysV x86-64 non-PIE image, use `seal bundle prove ./app --library std /path/to/abyss/pods/std/seal --json` and the matching `check`. The image may have its execute bit cleared. Sonar builds and links the image. Seal reads ELF bytes. Neither proof action launches the target or follows a recorded concrete execution.

The default root is the global `main`, including the hosted adapter emitted by Abyss. The default request also checks the local files under `seal/specs/`. An explicit `--entry NAME` restricts the selection to that root and its dependencies. Reserve `main` for the automatic property. An optional `seal/uses` lists required contract names in the statically discovered dependency closure. That list cannot certify that a particular branch runs. Source profile fields and the old per-profile locks are obsolete. Regenerate `seal/seal.lock` and its certificate together.

| Check | Interpretation |
| --- | --- |
| `mode == "check"`, `ok`, `certificate_checked` | The certificate matched the inputs and the mathematical evidence checked. `replayed` is a compatibility name for this last result. |
| `engine == "symbolic"`, `program_executed == false` | The checker reconstructed symbolic obligations from the image. |
| `entry == "main"`, `memory_safety`, `end_to_end` | The checked scope extends from hosted entry through modeled returns under the listed assumptions. |
| `steps`, `checks`, `loops` | Instruction visits, generated checks and loop cut visits across symbolic states and contracts. These are independent of the runtime counters in a trace. |
| `snapshot_words`, `scan_windows`, `cell_summaries` | Symbolic visits to raw word stores, generalized scan ranges and verified scalar-cell calls. Counts include alternatives and repeated states. |
| `functions` | Contract providers, individual bodies, inline dependencies and assumptions. Review the ELF digest, approved checker and expected dependency set separately. |

A successful `prove` issues evidence. `status` compares artifacts only. Neither can set `end_to_end`. An unsupported instruction on a reachable edge, an unresolved proof obligation or resource exhaustion prevents acceptance. A failed proof can reflect a weak invariant. Check the PC and symbolic witness before diagnosing a program error.

A failed obligation inside an expanded callee can have a different owner and instruction site. Use `failed_contract` for the enclosing proof, `failed_symbol` for the exact linked function and `symbol_offset` for the byte displacement from its start. For example, an unsupported register spill during native root capture belongs to `abyss_gc_read_roots` even when the proof starts at `main`.

### Span contracts

The [slot contract](../../pods/std/seal/specs/take.spec.seal) selects `take` through `from gc_allocate`. This keeps automatic library discovery from assigning the slot contract to an unrelated function with the same name. When the scoped body does not match, hosted analysis follows the actual call. Explicit requests for a missing contract still fail.

The slot proof assumes separated payload and metadata ranges, a valid cursor, a small-object stride, and sufficient extent. It checks the returned pointer, cursor advance and packed descriptor including the atomic bit. The [bitmap reset](../../pods/std/seal/specs/reset_marks.spec.seal) checks pointer exchange, the zeroed bitmap, cursor, limit and idle flag. `readonly(marked)` protects the linked bitmap across the swap. Each contract is proved separately for its input regions. The hosted proof expands structural callees to check their real accesses in the caller's heap. These are separate claims from the collector's choice of live objects.

For a range beginning at `index * stride` with length `size` inside `count * stride`, the checker can discharge the bound when `index < count`, `size <= stride` and both `count` and `stride` are below 2^32. Those conditions prevent unsigned multiplication overflow. The full machine-width comparison remains available outside this case. This reduction is part of the trusted model. The search for a witness to the precondition tries comparison boundaries and checks any candidate against the entire guard. A witness establishes only that the domain is inhabited.

### Native conservative collection

[Reef](../../pods/seal/examples/reef/main.a) uses `GC.new()` and `List(List(i32))`. A helper builds the row and returns. Its buffer remains reachable through the outer list. The executable calls `gc.collect()`, checks membership of both buffers and reads the values. The checks are ordinary application branches. Seal must rule out the trap on every modeled path. There is no supplied root set, pin, wrapper, or local proof file. Run the package commands above from the Reef directory. With default growth the four-element buffers occupy different size classes, 16 bytes for the row and 160 bytes for the table. The regression suite also checks a shared size class and a list of boxed pointers. In a separate build it removes child traversal from a temporary copy of the collector. The same membership test must then admit a counterexample.

1. The [machine](../../pods/seal/machine.a) follows the linked register spills and the hosted stack boundary. [Snapshot transfer](../../pods/seal/snapshot.a) interprets isolated local scanning code against live frames and mapped globals. It checks bounds and contiguous eight-byte writes to owned storage. Exact whole pointer slots retain their identity. A partial, unknown or ambiguous word can be any candidate, including an interior pointer.
2. The checker divides indexed scans into ranges around known heap pointers. It checks a symbolic cursor inside each range, verifies its unit step and carries the unchanged state to the boundary. A change to tracked storage requires another analysis with that state. It visits known pointer positions separately. Short bounded payload scans can follow each index with symbolic data. Independent alternatives retain distinct states at joins.
3. For an exact one-cell contract, a caller can lend an interior scalar word of a live allocation. The checker validates access, gives the callee the original value and substitutes its verified return and full-width store. The [mark bit contract](../../pods/std/seal/specs/gc_mark_once.spec.seal) uses this rule. Other structural operations, including slot allocation and bitmap exchange, still expand in the calling heap alongside their separate library proofs. An individual instance can require expansion when a family postcondition leaves the exact layout unknown.
4. A second cycle can read a survivor bitmap through a symbolic word index. The checker resolves matching aligned word stores in program order over the original fill. The proof includes allocator failure. The collector can skip a cycle when it cannot acquire its scratch storage. The [regression tests](../../scripts/test_seal_memory.py) also challenge a false assertion that the collection count never advances. Check the actual property and dependencies in addition to the counters. A static call edge alone cannot establish that the call succeeds.

The [automatic collection regression](../../scripts/test_seal_memory.py) also replaces the direct collection in Reef with `gc.alloc_atomic(1048576)`. The request crosses the default threshold. It verifies that the collection counter advances by at most one on this request. It also checks zero initialization of the last byte on success and membership and data of both buffers on return, including allocation failure paths. A separate single-list case must reject the assertion that the collection count stays at zero. These cases use the native root reader. The test removes execute permission from the linked binaries before verification.

A verified interior fill of 4097 to 4294967295 bytes in an owned heap allocation can use a single repeated-byte record. The call must establish the destination bounds. Reads must fit the recorded interval or use another initialized slot. A newer store takes precedence. An ambiguous overlap can leave the result unproved. This rule does not grant writes into an adjacent object, borrowed stack window or unknown-length range.

The [offset index](../../pods/seal/model.a) keys intervals by the complete symbolic word. The machine can distinguish pointers into distinct live allocations when both are non-null and strictly within their extents. A one-past pointer cannot use that rule. A repeated address difference reuses a symbolic input when both ordered operands have the same object identity, null condition and offset bits. A numeric left operand uses its exact bits instead. Stack and saved-register tokens stay outside this cache. The solver reuses deductions from matching symbolic conditions. The [certificate](../../pods/seal/certificate.a) shares repeated instruction layouts, positions, obligation labels and bit vectors. It stores consecutive bit identifiers as runs. The checker reconstructs those records from the linked image and symbolic state. The [circuit](../../pods/seal/circuit.a) checks dependency order even for unused gates. Only wires in the claim's dependency cone get dense BDD and HOL result slots.

The same CFG handles explicit contracts and generated entry obligations. The current symbolic model admits up to 2048 input words, 1572864 indexed gates and 1572864 instruction visits per graph. A certificate may occupy at most 64 MiB. A `circuit_budget` failure reports that gate construction reached its limit. In particular, replacing the shared Panel allocation with two independent boxes can exceed this budget during conservative lookup. This is an incomplete proof, and a successful result on another build cannot certify it. Other budgets apply to proof size, state splitting and loop analysis. Exceeding a limit leaves the claim unproved.

If BDD reduction is incomplete during proof generation, Seal can still search the Boolean circuit for a counterexample. It propagates the precondition and the negation of one original obligation at a time, then checks the candidate assignment against the unreduced gates. A validated violation gives `S402`. Otherwise the result remains incomplete. This rejection path cannot issue a proof. Hosted diagnostics keep inputs that feed the failing obligation or its guard. A witness describes the symbolic model, including its abstractions. It need not describe a reproducible OS execution.

### Verify a list of interface values

[Panel](../../pods/seal/examples/panel/main.a) puts `Gauge(u32)` and `Gauge(u64)` in one GC box. Their `Dyn(Reading)` handles share a list and point into that box. The creating function returns before collection. The remaining code tests membership and dispatches to both methods. On the optimized native build the two `read` targets have the same name and different linked addresses. Run `sonar seal prove --json` and `sonar seal check --json` in the example directory. Check both `read` addresses in `dispatches` and inspect the snapshot counts. A successful result covers this executable and its handled allocation failures. It does not establish a theorem for every instantiation or arbitrary heaps.

A symbolic aligned allocation may have an unknown base. The [memory model](../../pods/seal/model.a) can still recover an exact distance between offsets derived from the same alignment. For a scalar read across multiple writes on the stack or fresh storage, it resolves the latest initialized byte at each address in little-endian order. It rejects missing bytes and partial pointer reads. The offset arithmetic and byte assembly are part of the trusted memory model.

### Inferred loop invariants

The [graph](../../pods/seal/cfg.a) and [machine](../../pods/seal/machine.a) serve explicit contracts and the generated entry property. The [inductive rule](../../pods/seal/inductive.a) identifies loop blocks through dominators and back edges. It replaces changing live scalar registers with arbitrary words and drops stale flags. One symbolic step must preserve the frame and live pointers. An eligible zero-based indexed writer carries an initialized prefix. Increasing its length requires a store at the old boundary on every continuing path. The exit guard must justify subsequent reads. Stable initialized data may be read as arbitrary values. This abstraction deliberately loses correlations between reads.

For a finite object chain, structural steps can descend to an earlier allocation identity or remove live objects. Cost can depend on the number of shapes, branches and linked functions. Some explicit contracts use bounded symbolic `unroll`. The inferred safety rule has no termination claim. Explicit `variant` contracts retain their own progress obligations.

### Memory and trust boundary

The checker models memory in live stack frames, writable ELF symbols and distinct allocations. An inline callee can borrow a live window of its caller's stack. The checker tracks writes and expires the view on return. A reference to the borrowed frame written back into that same frame regains its caller-relative offset. This preserves an allocator pointer in a caller-owned collection. For a finite prefix of indexed heap probes, a known index can be checked directly before applying the general loop rule. The [capacity contract](../../pods/std/seal/specs/next_pow2_min16.spec.seal) gives the exact saturated power of two. The shared Arena test uses a list key to insert and retrieve a value in a map whose requested capacity rounds from 17 to 32. Modeled libc calls admit allocation failure. A successful resize transfers tracked contents and invalidates the old allocation. Failure preserves the original owner. At a hosted return, a successful allocation must have been freed or remain reachable through tracked whole pointer stores from static storage. Overwriting the last such pointer removes its evidence of retention.

The claim covers modeled machine accesses, initialization, allocation lifetime, ABI preservation, trap exclusion and retention. Application checks such as the two `contains` calls in Reef add concrete obligations about logical membership. The default claim alone does not establish a general suballocation lifetime theorem, reclamation of every unreachable object, safety under arbitrary arena resets or termination. Unbounded heap graphs, arbitrary span counts, indirect finalizers, recursion and concurrency need additional reasoning. A loop changing ownership and map slots can still stop at `S503 loop_frame`. [Ledger](../../pods/seal/examples/ledger/) and [Canopy](../../pods/seal/examples/canopy/) remain workloads for extending that model.

The model assumes distinct valid non-wrapping allocations, the specified libc behavior and the mapped hosted stack. The trusted base includes ELF loading, SysV and private leaf conventions, the decoder, lifter, symbolic machine, snapshot provenance, offset intervals, scan induction, loop abstraction, region and retention rules, SSA merges, call substitution, deduction reuse, circuit reductions, cone selection, evidence checker and HOL kernel. The checker reconstructs the symbolic proof conditions and checks evidence for the resulting equations. Machine-to-equation correspondence remains trusted. The scope excludes startup before `main`, runtime internals, the OS and teardown after return. Regenerate locks and certificates for `seal/symbolic/10`.

## What verification establishes

Seal evaluates proof functions in a separate process. Their work adds no runtime cost to an Abyss program. Each run starts with a fresh kernel. It accepts a theorem only when all assumptions have been discharged and the conclusion matches the goal up to renaming bound variables.

`check FILE` verifies statements in the author's own file. For an independent result, pin the checker and specification separately, run `verify` and confirm every expected goal. Choosing the name `Byte` for a type variable supplies no arithmetic or memory semantics. Use `binary` to connect a `byte`, `pair`, `read`, `buffer`, `loop` or `fn` contract to the selected function in a linked ELF file.

See the [Seal reference](../../pods/seal/README.md#rules) for the full rule list, file limits and diagnostic fields.

---

[← Previous: Pods & Testing](08-pods-and-testing.md) | [Back to Table of Contents →](../README.md)
