---
name: abyss-seal
description: >-
  Write, repair and verify .seal proofs in Abyss using Seal's HOL kernel.
  Use for reusable proof functions, Seal JSON diagnostics, check, goals,
  verify and symbolic BDD verification of linked x86-64 functions against
  independent .spec.seal contracts, including u8/u16/u32/u64 arithmetic,
  branches, overflow, preconditions, postconditions, counterexamples and
  bounds, guarded stores, CFG cuts, SysV call summaries, object frames, map and fold loops,
  layouts, certificate replay, Sonar package locks, symbolic heap safety, inferred loop invariants,
  monomorphized instances, closure reports and Seal tactic imports.
---

# Proving goals with Seal

## Pick the right task

- **Independent verification.** Keep the supplied specification and trusted checker fixed. Edit the proof file only. If asked to design a specification too, state its assumptions and separate that work from proving it. A goal written by the proof author needs independent review before it can stand for an external requirement.
- **Exploration.** For a self-contained theorem, use `theorem name : statement by proof` in a `.seal` file and run `./seal check FILE --json`. Report this as a check of the authored statement.
- **Linked functions.** For a final x86-64 executable and word contract, use the binary workflow below.
- **Missing model.** A declaration such as `run: A -> B` gives an uninterpreted function. A successful `refl(run(x))` establishes only reflexivity. Identify missing semantics or missing links to actual bytes before making a program-level claim.

## Verify an executable

1. Pin the checker, independent `.spec.seal` and final linked ELF. Use a Linux x86-64 non-PIE executable with a static symbol table. Keep ordinary local functions when they have a unique linked body. For duplicate names use `fn value(n:u64) -> u64 from left`, `from main/main/left` or `instances` for one shared contract. Direct targets must remain distinguishable after optimization. Check the ABI against the intended signature. A `byte` contract takes `DIL` and returns `AL`. For `pair` the low `w` bits of `RDI` and `RSI` enter and the low `w` bits of `RAX` return. ELF symbol names do not establish widths.
2. Choose the [contract](../../../pods/seal/README.md#symbolic-word-contracts) independently. `byte flags = one zero x5 n4 x3 n2 x1 n0` lists bits 7 down to 0. `pair u64 sat64 = select(carry(x,y),full,add(x,y))` specifies 64-bit saturation. Widths are `u8` (default), `u16`, `u32` and `u64`. Decimal constants must fit. Use `carry` and `borrow` for unsigned boundaries, `overflow` and `sub_overflow` for signed ones, `lt` for unsigned comparisons and `slt` for signed comparisons. A predicate returns a full-width 0 or 1. Check upper bits when the implementation returns a boolean.
3. For `pair`, `read`, `buffer` and `loop` write `prove result by bdd(machine)`. For `byte` use `prove result by normalize(machine)`. The latter remains compatible with `pair`. Run `./seal binary ELF SPEC PROOF --json` once per contract. The checker supplies the input and binds the goal. The `goals` command reads logical specifications only.
4. For `S501` inspect the contract grammar and numeric range. For `S502` inspect the symbol, ELF type and executable mapping. For `S503` inspect the reported offset for unsupported operations and reads of undefined bits. `S010` means reduction is incomplete. Do not lower the width or weaken the contract to force a pass. For `S504` reject the result and retain all three files and the checker version.
5. For a `pair` failure `S402` with `counterexample`, preserve `x`, `y`, `expected` and `actual` using lossless integer parsing. The actual value comes from the decoded model. Reproduce the input in a trusted test build. Check the ABI, signedness, literal encoding and instruction widths. Keep the requirement fixed. When authorized to repair the implementation, change the code, relink and rerun. Without a witness, check the script first.
6. Require exit status 0, `ok: true`, `mode: "binary"`, the intended `symbol` and `contract`, and exactly one proved `result`. Reject any counterexample. For `byte` expect `inputs: 256`. For `pair` check `method: "bdd"`, `width: w`, `input_bits: 2w` and `inputs` equal to 2^(2w). Report the artifact, address, bytes and scope. The domain size counts possible inputs. Use `steps` and `nodes` for symbolic work. Recheck after relinking.

The kernel checks the original circuit equality conditional on three [selector laws](../../../pods/seal/README.md#trust-boundary). It checks the BDD transformations using kernel theorems. Extraction, register semantics, translation of the independent contract and construction of the raw goal remain trusted. Restrict conclusions to the selected return bits and any explicit bounds obligation under the ABI. The caller, loader, compiler and complete program remain outside the result.

Run `./abyss test-pods` for the repository integration suite on Linux x86-64. If the task forbids running subject binaries, use `SEAL_SYMBOLIC_ONLY=1 ./abyss test-pods`. Report that this skips the differential executions. The checker and ordinary unit tests still run. The [binary tests](../../../scripts/test_seal_binary.py) include a contract differing at only one of 2^128 input pairs, a truncated 64-bit instruction, altered branches, malformed files and wrong proofs.

### Produce and replay independent evidence

For `fn` manifests including optional layouts, use a fresh output path and two processes.

```sh
./seal prove ELF SPEC -o CERT --json
./seal check ELF SPEC CERT --json
```

An explicit proof script can precede `-o`. `binary ELF SPEC [PROOF]` accepts every contract form. The default script is `prove result by bdd(machine)` except for `byte`, which uses `normalize(machine)`. Supply custom loop definitions explicitly. The replay command takes no proof or module arguments. `check FILE` still checks an authored theorem file.

1. Pin the specification, release ELF and trusted checker separately from the evidence. Compare `elf_sha256` and `spec_sha256` to independent hashes of the complete files. Inspect `model` and all `runtime(libc)` declarations. Require exit status zero, `mode` equal to `check`, `format` equal to `SEALVC06`, `ok`, the proved `result`, the expected ordered members and call edges. A digest binds data and conveys no author identity.
2. On `S507` reject the trace. Keep the inputs and the exact checker revision. Regenerate on every changed ELF or specification. Do not retry on a different optimization level and attribute success to the failed image.
3. Report the [shared trust boundary](../../../pods/seal/README.md#trust-boundary). Replay compares IR, branch, memory, phi, call and gate events, checks selected x86 encodings and scalar updates, validates propagation, bounds and guard evidence, and checks the dependency-ordered BDD derivation. The kernel also proves normalized local selector, arithmetic and comparison equations. Inspect `events`, `decoded_rules`, `checked_updates` and `local_lemmas` even for zero residual nodes. The binding to actual wires and semantics stays trusted. The script and proof search are outside acceptance. Replay, hashing, parsing, the lifter, CFG and SSA, ABI and memory effects, word identities, slicing and VC generation still require trust. Zero nodes can mean the shared translation simplified everything. A successful replay certifies the conditional residual equations under this model.

For small finite loops try `unroll N` with 1 to 128 loop-header visits per path. Use this independently of `invariant`. A reachable continuation fails with `unroll_limit`. Check the [size-class proof](../../../pods/std/seal/specs/class_index.spec.seal) for an example. A decoded `ud2` must be unreachable.

### Verify memory from hosted main

- Pin the expected ELF, checker, entry, contracts and allowed imports independently. Use `sonar seal prove --json` and `sonar seal check --json` on a Linux x86-64 pod. For an existing unstripped non-PIE image use `seal bundle prove ELF --library std /path/to/abyss/pods/std/seal --json` followed by `bundle check` with identical arguments. Keep `seal/seal.lock` paired with its local certificate. The old manifest selector and memory profile flags have been removed.
- The default verifies the global `main` and local spec files. `--entry main` verifies just the hosted closure. Never supply a replacement `main.spec.seal`. Optional `seal/uses` names required static contract dependencies. Only claim end-to-end coverage when the checker exits zero with `mode=check`, `entry=main`, `ok`, `engine=symbolic`, `program_executed=false`, `certificate_checked`, `memory_safety` and `end_to_end`. Inspect every assumption. Status is a freshness check.
- For a nested failure inspect `failed_contract`, `failed_symbol` and `symbol_offset`. Scope a library contract with `from caller` when a name is shared. See [slot allocation](../../../pods/std/seal/specs/take.spec.seal) and [bitmap reset](../../../pods/std/seal/specs/reset_marks.spec.seal). Keep the payload and bitmaps separated, grant writes precisely and use `readonly` on linked regions that remain untouched. Validate the real caller separately. A verified slot or bitmap operation cannot establish root coverage or sweep correctness.
- [Harbor](../../../pods/seal/examples/harbor/main.a) exercises vector allocation, arena storage and a GC-allocated report without annotations. Seal symbolically checks bounds, initialization, release and retention through static pointer fields. The libc model includes allocation failure. Distinguish machine allocation bounds from the logical size of a slice, lifetime after arena reset, collection reachability, functional correctness and termination. A successful allocation proof does not cover a populated conservative collection. Never replace native root capture with a synthetic root set to claim that coverage.
- Use [Reef](../../../pods/seal/examples/reef/) to exercise a nonempty conservative collection on native x86-64. The entry uses `List(List(i32))`. Start with `List(T).empty(&gc)` and handle failed `try_reserve` or `try_push` explicitly. Keep `gc.collect()` and subsequent use in the actual program. Ordinary trapping constructors need a proof that allocation cannot fail.
- Inspect `snapshot_words`, `scan_windows` and `cell_summaries` after the matching check. They count symbolic work. Review assumptions, the actual property, and a negative test that challenges it. For logical membership, check the bitmap through `gc.contains` in a regression case. The [scope](../../../docs/04-reference/09-seal.md#native-conservative-collection) covers the selected binary, including allocation failure and conservative false positives. Do not extrapolate to arbitrary object graphs, finalizers or all type instances.
- For a verified single scalar cell, declare a fixed `region` and matching `modifies`, capture the entry value with `let` and give a deterministic scalar result followed by a full `storeN`. See [mark once](../../../pods/std/seal/specs/gc_mark_once.spec.seal). Check the actual call summary count. Structural and weak instance contracts can still need inline analysis. Regenerate evidence for `seal/symbolic/10` with `ir-events-v5`. Repeated positions, check labels and words share records. Consecutive wire identifiers use run encoding. Reused pointer differences depend on both ordered operands, including their offsets and null conditions. Snapshot reconstruction, offset bounds, scan induction, partitions, summary substitution, deduction reuse and cone selection remain trusted.
- The [memory suite](../../../scripts/test_seal_memory.py) verifies the default 16-byte and 160-byte buffers in separate spans. It also checks a shared size class, boxed pointers and a collector mutation that drops transitive marking. Keep the mutation rejected. The automatic case replaces `gc.collect()` with a 1 MiB allocation at the default threshold. It verifies both buffers across successful and failed allocation. Preserve the counterexample to a never-collected claim. A large interior fill grants initialized bytes only in the verified range of an owned heap allocation. For Arena-backed maps, the [capacity summary](../../../pods/std/seal/specs/next_pow2_min16.spec.seal) specifies the exact rounded size. A bounded prefix of known indexed probes can keep precise store values. This does not provide an invariant for arbitrary map updates.
- An incomplete BDD reduction can still produce `S402` when a candidate falsifies the original obligation under its guard. This diagnostic can only reject. Hosted witnesses omit unrelated inputs. Treat an absent input as unconstrained by this failure.
- Inspect `obligation` and `pc`. A witness can include arbitrary loop words, allocation outcomes and abstract loads. For `initialized_step` inspect skipped writes and the cursor stride. For `loop_frame` provide a contract for the changing state. Keep unsupported execution paths unproved. Use `shl(x,n)` and `shr(x,n)` for 64-bit shifts with masked counts.
- Read [the scope and TCB](../../../docs/04-reference/09-seal.md#check-a-closed-executable). The mathematical certificate checker shares the ELF frontend, lifter, CFG, loop and memory abstractions, call rules and VC generation with the producer. The HOL kernel checks the resulting equations.

### Verify dynamic dispatch

- Check the [ordinary Dyn example](../../../pods/seal/examples/dispatch/main.a) first. Hosted verification follows initialization and current memory contents. Keep the real constructors, `dyn` and `view` calls. No extra annotations or exported wrappers are required.
- For each register or base-relative `FF /2` call, inspect `dispatches` from both `prove` and `check`. Compare PC and target address as well as name. Several monomorphizations can share one name. Distinguish the actual symbolic edges from the conservative list of address-taken functions in the lock.
- On `call_target`, check the source of the pointer, its initialization and whether the linked entry set covers every live choice. A table write replaces the old slot.
- For isolated contracts, use `slot(table,offset,method)` on a declared region. The optional fourth name selects by a direct dependency. The [Arena example](../../../pods/std/seal/specs/arena_alloc.spec.seal) assumes the OS allocator table and checks the resolved methods. Each slot is an eight-byte precondition. It cannot certify that hosted startup produced that table.
- Rebuild old locks and certificates together. The ELF resolver, dispatch and ABI rules, symbolic path coverage and memory model remain trusted. See [scope](../../../docs/04-reference/09-seal.md#verify-dispatch-through-an-interface).

### Verify a package or entry point

1. Pin the expected roots, full ELF, contracts, checker and allowed assumptions independently. From the pod root use `sonar seal status --entry NAME --json`. On Linux x86-64 all three actions relink with `-O2` by default. Keep the optimization flag and entry fixed. Omitting the entry includes hosted main and all local specs. Ordinary Sonar builds and tests skip Seal.
2. Place one matching `fn` per `seal/specs/NAME.spec.seal`. Optional `seal/proofs/NAME.seal` scripts each prove the combined goal. Resolved dependencies supply contracts by linked symbol. Never copy a dependency contract into the consumer. Missing and duplicate providers, unresolved call targets and cyclic summary dependencies block full coverage. Review the [consumer example](../../../docs/04-reference/08-pods-and-testing.md#verifying-a-pod-with-seal).
3. When authorized to issue evidence, run `sonar seal prove --entry NAME --json`. Preserve `seal/seal.lock` and the named `.abyss/seal-cache/*.vc` as paired artifacts. For an existing release image use `seal bundle prove ELF --entry NAME --library POD DIR --json` from the same package root. DIR is the provider's `seal/` directory. Keep an existing lock unchanged during independent verification.
4. Require the matching `check` command, exit zero, `ok` and `replayed`. Match each row and assumption to the reviewed policy. `status` only compares hashes. Check every `stale_callees` chain and `resolved_spec_path`, starting at changed leaves. Reject unexpected `assumed` rows. Inspect `obligation`, `pc` and named counterexamples. Closure discovery, model interpretation and artifact selection remain trusted. A successful entry closure covers only its declared properties.
5. Declare an exact pointer alias with `region(p,n) alias(view,p)`. The earlier argument owns the sole region. `readonly(p)` forbids write grants through both names. A scalar scan can write before return if every continuing edge preserves memory. Keep affected regions intact before a range cut. A sole `fill`, `map` or `fold` postcondition can supply an automatic inlined cut. Consume pure `u64` fold results in `ensures` with the identical closed recurrence, snapshot, length and seed. See [the slab and WAL contracts](../../../pods/seal/examples/slabwal/).

### Verify a manifest of linked functions

Use `instances` after a shared `fn` signature to require every same-name body, as in the [vector example](../../../pods/seal/examples/grove/vector.spec.seal). Match each intended type's ABI and layout before reusing a contract. Check the per-address manifest. If the code was inlined, verify the caller. A name match alone conveys no type information.

Use [function manifests](../../../pods/seal/README.md#function-manifests) for stack frames, direct calls, multiple regions, wide operations and branched loops. Keep one `.spec.seal` file with callees first and the requested entry last. Use the default proof or supply `prove result by bdd(machine)`. Start from the [worked ELF examples](../../../pods/seal/examples/functions/).

1. Inspect actual linked symbols and disassembly. Declare up to six `u8`, `u16`, `u32`, `u64` or `ptr` arguments in SysV order. Verify the low result width in RAX. The symbol table cannot supply the source signature.
2. Declare separated `region(p,n)` objects and `modifies(p,start,length)` for every permitted write. Use `requires`, `ensures` and `old(load64(p,0))`. Check alignment, nonwrapping lengths, exclusivity, initialized data and stack premises independently. Keep the existing `loop` mode for overlapping `mem_move`.
3. Prefer logical cuts in reverse postorder. For example `invariant i le(i,n) variant sub(n,i)` names a fresh counter. Seal derives natural headers and liveness and recognizes a leading index comparison, a tracked counter spill or an indexed operation in a rotated loop. Use `invariant OFFSET(counter,live...) predicate variant rank` only for a build-specific contract. Keep live scratch registers in that form. A chain requires a finite disjoint list and `variant tail`. Nested cuts and memory summaries in a step are unsupported.
   - Use [portable contracts](../../../pods/seal/examples/portable/) for `contains(xs,ys,n,x,y)`, `fill(xs,0,n), fill(ys,0,n)` and pure scalar calls inside loops. Give each fill its own `modifies` and `ensures`. A Boolean bound alone does not establish search correctness. Check identical logical contracts on the native `-O0` and `-O2` images and the scalar GCC build when available.
   - `mul` wraps at 64 bits. `div` and `rem` are unsigned. Prove a nonzero divisor and rule out quotient overflow. Name entry cells with `let(previous,load64(p,0))`. The checker can fold equal circuits and propagate a guard. Full nonlinear identities can exceed the BDD budget.
   - For the optional Snake checkout use `python3 scripts/test_seal_snake.py tmp/abyssc-current seal ../snake-seal`. Preserve the supplied specifications. Check actual call edges since inlined code has no summary edge.
4. Require `method` equal to `vcgen`, a proved `result`, the intended manifest members and the correct absolute call addresses. A `summary` target has an earlier certificate. `inline(new)` expands a particular linked constructor. Name each nested helper explicitly up to eight acyclic calls. A proved summary takes precedence. A `cleared` chain may keep its cursor in one stack slot or a live register. `runtime(libc)` is an explicit external assumption for allocator imports. Report these distinctions.
5. On rejection inspect `obligation` and absolute `pc`. Preserve decimal strings in the `counterexample` array. `call_pre` needs a valid incoming state, `frame` checks write permissions, `bounds` checks the entire operand and `abi_callee_saved` checks restored registers. An arbitrary loop state may indicate a weak invariant. Keep the required behavior fixed.
6. State the trust boundary. The HOL kernel checks conditional equations for the residual circuit and numeric induction rules. The TCB includes the ELF and runtime models, SysV adapter, x86-to-IR lifter, CFG, dominance and liveness, guarded SSA and memory phi merges, call composition, range and list rules, word simplifications, pruning, obligation slicing, domain witnesses and VC generation. Inspect `blocks`, `joins`, `pruned` and `residual` per member. A zero residual count means translation discharged all checks. Keep the executable, ABI and caller assumptions with the result.

### Write behavioral manifests

- Use `layout Ring { head:u64, count:u64, cap:u64 }`, `r:Ring` and `r.cap` for naturally aligned unsigned fields. Check offsets against the ABI. Declare `region(r,0x18)` and explicit frames. Hex, infix operations and `--` line comments work in function manifests. Use `and` and `or` between predicates, `&` and `|` on bits, and `=>` for implication. Prefix calls remain supported. Parenthesize comparisons after `not`.
- For one byte per iteration use `invariant i map(dst,src,n,byte ^ key) variant n - i` and the same `map` in `ensures`. Separate source and destination and declare `modifies(dst,0,n)`. For a live u64 accumulator use `fold(src,n,0,acc * 31 + byte)`, including the seed and result. Test an incorrect step and a wrong variant. See [the portable fixtures](../../../pods/seal/examples/portable/).
- Separate the frame from the value guarantee. A wide or symbolic `modifies` clause alone permits arbitrary values. Symbolic ranges become opaque after the call. A scalar summary may borrow one fixed, initialized and aligned local object. Confirm the callee proves every property the caller needs, in both directions when appropriate.
- Use `python3 scripts/test_seal_pktvault.py tmp/abyssc-current ./seal ../pktvault-seal` for the optional packet fixtures. Inspect `tail` and `leaf` edges for optimized function fragments. The model includes an advancing pointer cursor, selected zero-vector stores and `rep stosb` with the direction flag clear. Treat unsupported SIMD loops, alias guards or exhausted budgets as unproved. Report the exact builds and preconditions.

### Guard a property

```text
pair u64 add64
requires eq(carry(x, y), zero)
ensures eq(lt(result, x), zero)
```

Keep the input domain independently justified. Use an optional `requires` followed by `= expression` for an exact result or `ensures predicate` for a relation. Check [the examples](../../../pods/seal/examples/contracts/). Predicates are comparisons, flags, 0, 1 or combinations of predicates. Inspect `admitted` for one satisfying assignment. The report counts the full input domain before restriction. `S505` means the precondition admits no inputs. Check the word width and intended bounds. A reference to `result` alone cannot guarantee a meaningful property. Review the relation too. A failing postcondition reports the computed word as `counterexample.result` and the predicate as `actual`.

### Verify one indexed byte read

```text
read read_next length 16
requires lt(x, 15)
ensures and(eq(offset, add(x, 1)), eq(result, byte))
```

1. Inspect [the read model](../../../pods/seal/README.md#bounds-for-one-byte-read) and [fixtures](../../../pods/seal/examples/reads/). Confirm the ABI `fn(p &u8, index u64) u8`. The caller must guarantee a live, initialized, contiguous and readable region starting at `RDI` for the full decimal length without address wrap. This obligation stays with the caller.
2. Use `x` for `RSI`. Only `ensures` can observe the effective 64-bit `offset` relative to the original base, the arbitrary loaded `byte` and the returned `result` in `AL`. Require the intended address and returned value when functional correctness matters. A `read` always proves `offset < length`, including when `ensures` is absent.
3. Check `method: "bdd"`, `width: 64`, `input_bits: 72`, `read.length`, `read.size: 1` and the load at `address + read.pc`. One straight-line indexed `MOVZX` byte load is supported. Writes, branches in a read function, untracked pointers and other accesses fail closed.
4. For `S402` inspect `counterexample.x`, `offset` and `length`. Never execute an out-of-bounds witness. In bounds, compare `byte` and `result`. Report the exact region assumption and the selected instruction. This establishes no guarantee about caller lifetime, stack accesses, races or the complete program.

### Verify a buffer transformation

For `fn(p &u8, i, j u64)` use the [buffer workflow](../../../pods/seal/README.md#whole-buffer-updates) and `prove result by bdd(machine)`. Confirm a live, initialized, writable, exclusive region separate from stack and code. Check `buffer.accesses` against the linked instructions. Example for [swap](../../../pods/seal/examples/buffers/swap.spec.seal) follows.

```text
buffer swap length 16
requires and(lt(x,16),lt(y,16))
ensures store(x,old(y)),store(y,old(x))
```

Keep equal indices in scope. All sources use entry bytes, the last store wins, and omitted bytes must stay unchanged. Use `ensures unchanged` for an identity. Inspect `counterexample.initial` and `failure`. Never execute unsafe inputs. Report the region assumption and the exact binary. A resource error leaves the claim open.

For a branch use `ensures when(lt(x,y),store(x,old(y)))`. An inactive update imposes no bounds. A machine read on an active path still requires a valid offset even if nothing is stored. Combine predicates using `and` and `or`. At a join, `buffer.accesses` may repeat a PC. Check both branch outcomes, nested guards, aliases and preservation outside the write set. See the [branch fixtures](../../../pods/seal/examples/branches/).

### Verify a scalar fill loop

```text
loop mem_set invariant prefix(r11) ensures fill(value)
```

1. Follow the [build and verification commands](../../../pods/seal/README.md#scalar-fill-loops) for `std/mem.mem_set`. Inspect the final symbol and its counter. The native fixture checks `mem_set` with R11. The scalar GCC build checks `fill` with RAX. Keep the final build flags and symbol explicit. A proof of one artifact does not carry to a different build.
2. Check the ABI. RDI holds the destination, SIL the byte, RDX the unsigned length `n`. Specify `fill(value)` for the input byte or `fill(0)` for zero. State the valid nonwrapping, writable, exclusive region and disjoint private stack assumptions. The checker verifies no return value.
3. At the header require `i <= n`, the filled prefix up to `i` and unchanged memory beyond it. Use `prove result by bdd(machine)`. Require `input_bits: 72`, `loop.symbolic_bits: 208` and the expected counter, head, store and back-edge offsets. Check entry, store bounds, strict progress, upper limit, preservation and exit. The variant is `n - i`. A single symbolic step covers all counter values, including near full width.
4. For `S402` inspect `counterexample.failure` with `n`, `i`, `start`, `next`, `probe`, `old`, `offset` and `data`. A failing obligation can describe an unreachable state. Do not execute it. For `S503` inspect the frame layout, transfers, compare and store. Calls, vectorized loops and unrecognized invariants are outside the model.
5. Report this as a kernel check of the raw verification conditions under the selector laws. The translation and the argument from the conditions to total correctness by induction are trusted. Never generalize the result to libc, the whole program or the compiler.

## Import tactics

Put `import tactics` before proof declarations. Use `lift(f)(p)`, `atArg(x)(p)`, `chain(p,q,r)` or `byReduction(a,b)` from the [embedded source](../../../pods/seal/std/tactics.seal). For project helpers use `import helpers` with `--module path/to/helpers.seal`. Supply each dependency explicitly, up to 16. Use only imports followed by `name := fn(...) expression` in modules. Pass proof variables as parameters. Keep goals and contracts free of imports. A module error points at the failing definition. Follow `trace` across caller files.

### Verify loops, custom invariants, and two-region transfers

- Use `loop sym invariant prefix(r11) ensures fill(value)` (or a byte constant `0..255`) for scalar fills. Proof scripts for `loop` contracts automatically load `std/loops.seal` (`prefix` and `suffix`).
- Define custom invariants `fn(i,n,q,old,value)` and optional counter constraints `where fn(i,n)` using `lt`, `le`, `eq`, `and`, `or`, `not`, `select`, `add`, `sub` and `xor` before `prove result by bdd(machine)` (or import them via `--module`). `S506` reports invalid symbolic operands or mismatched widths.
- For two-region transfers (`dest` in `RDI`, `source` in `RSI`, `n` in `RDX`), use `ensures copy` (disjoint, adds `read` obligation) or `ensures move` with two invariants `prefix(fwd),suffix(bwd)` (allows overlap, adds `overlap` obligation and checks both forward variant `n - i` and reverse variant `i`). Append `returns dest` when the function returns `dest` in `RAX`.
- Verify `loop.induction == "hol-u64"`, `symbolic_bits` (`208` for `fill`, `216` for `copy`/`move`), and inspect `counterexample.failure` (`entry`, `bounds`, `progress`, `limit`, `preservation`, `exit`, `read`, `overlap`, `invariant`) and `direction` on `S402`. Two-direction `move` contracts allow up to `131072` BDD operations.
- Finite word induction is derived inside the HOL kernel (`pods/seal/induction.a`) with no new axiom; loop shape extraction, x86 translation and caller memory assumptions remain trusted.

## Run the logical proof loop

Use the trusted executable specified by the user. For local work in an Abyss checkout, the commands below run from the root. Build a missing development binary with `./abyss b-seal`. Keep a supplied pinned checker unchanged.

1. Run `./seal goals SPEC --json`. Record the nonempty list of goal names and targets. Read variable declarations and exact expressions from `SPEC`. The annotated target text in JSON is for display.
2. Start with a useful dependency. Write `prove name by ?` for the first unsolved goal. Run `./seal verify SPEC PROOF --json`. A hole always fails. Use its target and hint to choose the next step.
3. Replace the hole with a derivation. Bind a repeated step with `name := expression`. A successful `prove` binds a theorem that later proofs can use directly. Separate goals may be proved in dependency order. Do not redeclare names from `SPEC`.
4. Rerun verification after each meaningful repair. Work on the first failure. Keep the current goal, its declarations and the needed lemmas in context. If a target appears false or underspecified, explain the obstruction and preserve the original goal.
5. On the final files, require exit status 0 and valid JSON with `mode` equal to `verify` and `ok` equal to `true`. Compare the returned names and targets to the original list and require `proved: true` for every entry. Inspect the diff for unexpected changes. Report the exact scope, command and number of verified goals. An incomplete run, a timeout or a successful `goals` listing supplies no proof.

## Read and write terms

- In a specification, declare free variables with `x: A`, `y: A` and `f: A -> B`. Uppercase type names introduce type variables. Use `bool` for propositions. Arrows group to the right. Apply a curried function with `f(x)(y)`.
- Write `goal name : statement` in the specification and `prove name by proof` in the proof. Only a boolean term can be a goal. Enclose nested equalities in parentheses. Declare the binder of `lam(x, body)` before use.
- A term `x = y` is a proposition. A rule such as `refl(x)` produces a proof. `lam(x, body)` forms a logical term. `fn(arg) expression` constructs a script closure. Keep local steps in the proof file or import explicit helper modules.

## Editor sync

When Seal keywords, proof rules, word ops, or contract syntax change, update `abysslang/abyss-editors` (`vscode/syntaxes/seal.tmLanguage.json` and `neovim/syntax/seal.vim`, plus `helix/languages.toml` or `zed/languages/seal/config.toml` if file settings change).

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

For the repository's [example specification](../../../pods/seal/examples/spec.seal), a complete proof is

```seal
under := fn(g) fn(p) comb(refl(g), p)
prove identity by beta(lam(x, x)(y))
prove mapped by under(f)(identity)
```

Save the proof as `proof.seal` in a scratch directory. From the repository root, run `./seal verify pods/seal/examples/spec.seal PATH/TO/proof.seal --json`. Expect both `identity` and `mapped` to be proved.

## Repair by diagnostic

Use `file`, `line` and `column` to locate the failure. Inspect `expected`, `actual`, `target` and `hint`. For a closure, follow `trace` from the inner call to the caller. A hint is a candidate until rechecked.

- `S001–S005` indicate invalid syntax or declarations. Inspect the offending token and the file role.
- `S101–S103` and `S201–S205` concern names, arity, argument kinds or types. Check scope, currying and the distinction between propositions and proofs. Run `./seal rules` for exact spellings.
- `S301–S302` indicate a failed rule condition. Check which side each proof concludes and whether the arguments use the same types.
- `S400` marks a hole. `S401` reports a remaining assumption. Replace the assumption with a derivation or discharge it. `S402` means the closed conclusion differs from the target.
- `S407` indicates a missing, invalid or cyclic module. Check filenames and explicit dependencies.
- `S403–S406` concern forbidden operations, file roles or obligations. Reconcile proof names with the trusted specification. Keep every obligation.
- `S010` means a resource limit was reached. Reduce nesting, duplication or self-application. A resource failure leaves the question open.
- `S000` and `S011` indicate invocation or file errors. Check the command and input paths before editing proofs.

See the [worked derivations](../../../docs/04-reference/09-seal.md) for closure reuse and assumption discharge. Consult the [pod reference](../../../pods/seal/README.md) for grammar, CLI limits and the trust boundary.
