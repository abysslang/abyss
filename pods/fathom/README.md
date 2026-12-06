# Fathom

Fathom embeds the Abyss frontend and checks proof obligations over typed HIR with Z3. The compiler still treats proof directives as comments. Fathom supplies the source location and a concrete solver model when Z3 returns one. Malformed directives, unsupported code, solver errors, and inconclusive results fail verification. Every proof query requires a complete solver response, including queries used only to infer facts.

```sh
./abyss b-fathom
./fathom path/to/source.a
./fathom --coverage path/to/source.a
./fathom --project --coverage path/to/src
./abyss test-fathom
```

Fathom is included in Linux and Windows release bundles and is installed from a checkout by `./abyss install`. Install Z3 separately, then put it on PATH or set `FATHOM_Z3` to its executable. `--timeout-ms` sets the budget for each solver query; the default is 3000 ms. Fathom needs the Abyss standard library to resolve the source.

`--coverage` lists each analyzed function or specialization with its source location and the status of memory safety, termination, and declared logic. The summary reports counts and percentages. A function with no `ensures` or checked assertion has unspecified logic. Proofs are conditional on the declared preconditions and input model. A counterexample identifies an obligation and gives a solver witness for the modeled state; unknown or incomplete analysis never counts as a proof. When analysis stops at a failing obligation, the other properties remain unknown. A function relying on an unverified callee is also unknown.

`--project` scans `.a` files under the given directory and checks them together in one compiler session. It skips hidden directories, directories named `tmp`, and symlinks. Both single-file and project mode verify the requested files and check imported functions on demand, including dependencies outside the project directory. Unreferenced functions in those dependencies are skipped. Either mode exits nonzero for a refutation, missing proof, or tool error. The compiler emits its own frontend diagnostics and stops on invalid Abyss. Runtime global initializers in the requested files are reported separately and are not included in function coverage.

Repeat `--module NAME` to make additional modules full verification targets in the same compilation graph, even if no other target imports them. For example, `./fathom --strict --project --coverage compiler --module std/mem --module std/allocator` checks the compiler and both named library modules. Names use the compiler's normal module and platform resolution; relative names use the directory of the first requested source file.

`--strict` also rejects an empty function set. Use `./abyss test compiler-memory` to check the compiler source tree and the host's standard library modules in one strict run. The check selects the host platform's implementations and excludes the stdlib test fixtures. Set `ABYSS_TEST_COMPILER_MEMORY=true` to include it in an unfiltered compiler test run; `ABYSS_FATHOM_TIMEOUT_MS` sets its per-query budget. The full scan is opt-in while the project has unproved code. The proof integration tests check the compiler's literal decoder, lexer lookahead, and parser binding powers using Z3.

Fathom can use scalar integer and Boolean constants already resolved by the frontend, including imports. Enum-to-integer casts use the enum's backing width and signedness. Integer-to-enum casts with unmodeled values remain unsupported.

## Contracts

```abyss
half :: fn(input i32) i32 {
    --: requires input >= 0
    --: ensures result == input >> 1
    input / 2
}

check :: fn(input i32) i32 {
    --: requires input >= 0
    --: ensures result >= 0
    answer := half(input)
    --: assert answer <= input
    answer
}
```

Put `requires`, `ensures`, and a recursive function's `decreases` at the start of the function body. Preconditions constrain entry inputs; inconsistent preconditions are rejected. Every explicit and implicit return checks the postconditions. In a postcondition, `result` is the returned value and parameter names refer to their entry values. Assertions can refer to current locals and go between statements.

A direct call must establish the callee's preconditions, including calls through module namespaces, imported names, and re-exports. Fathom can infer exact results from small pure helpers, including nested calls, branches, early returns, and local assignments. For other helpers it uses their declared postconditions. Fathom verifies every callee separately against all inputs allowed by its signature and declared preconditions. An unmodeled external declaration or any other unverified dependency prevents callers from being proved. Counterexamples point to the call site for a failed precondition and to the defining file for a failed postcondition. For example, this needs no proof annotations:

```abyss
nonzero :: fn(value u32) u32 {
    if value == 0 { ret 1 }
    value
}

divided :: fn(value u32) u32 {
    42 / nonzero(value)
}
```

Fathom checks direct recursion using the lexicographic order of the original integer parameters unless the function declares `decreases`. The inferred order uses each parameter's width and signedness. An explicit rank must remain nonnegative and decrease strictly. Mutually recursive groups are rejected, including across files.

## Specification expressions

Specifications support implication (`==>`), equivalence (`<==>`), conditional expressions, `@sizeof(T)`, `@alignof(T)`, and `null`. A clause can continue on adjacent `--:` lines. A line that starts with a directive keyword begins a new clause.

```abyss
check :: fn(values [4]u32) {
    --: requires forall i: u64 :: i < 4 ==> values[i] == 7
    --: ensures exists i: u64 :: i < 4
    --:     and values[i] == 7
}
```

Quantifiers bind fixed width integers, Booleans, or an opaque `Ptr`. Fathom checks that the quantified expression is defined for every bound value. Put a bounds check on the left of `==>` in a universal quantifier, or before a read in a short-circuit `and` for an existential. Simple reads from array parameters at the bound index use an explicit solver trigger. An inconclusive solver response fails verification.

A specification can call a named, nonrecursive helper that Fathom can summarize. Fathom proves the helper's preconditions and checks the helper independently. Calls in quantified expressions, calls that pass or return pointers or slices, and effectful calls are unsupported. A helper call must be well-defined even in a conditional specification.

## Generics

Fathom uses the compiler's typed snapshot for each concrete specialization in the checked source. Explicit and inferred type arguments are both supported. Fixed-width integer and Boolean `cmpt` parameters bind to the compiler's concrete values and can be referenced by contracts. The same proof annotations are checked independently in every specialization.

```abyss
first_or :: fn(T type, values Slice(T), fallback T) T {
    --: requires values.len == 0 or readable(values[0])
    if values.len == 0 { ret fallback }
    values[0]
}

read_word :: fn(values Slice(u32)) u32 {
    --: requires values.len == 0 or readable(values[0])
    first_or(u32, values, 0)
}
```

Calls to concrete generic helpers use their checked contracts or an inferred result from a pure body. A successful specialization does not prove the source template for other types or compile-time arguments. An uninstantiated runtime template in a requested file is listed as unknown. Instantiations still need types and operations supported by the proof model.

Expressions support parentheses, Boolean literals and short-circuit `and`, `or`, and `not`, signed and unsigned comparisons, arithmetic, bitwise operators, shifts, integer `as` casts, decimal literals, and member access on modeled values. Integer arithmetic follows the operand's width and signedness, including wrapping and masked shift counts. Annotation expressions that may divide by zero or overflow signed division also fail verification. A type without a width inferred from an operand defaults to `i32`. Assignments to whole locals create fresh symbolic versions and merge across branches.

Fathom models Booleans, fixed-width integers through 64 bits, character literals, compile-time `@sizeof`, fixed arrays of any modeled type, records, tuples (`.0`/`.1` indexing and destructuring), enum values, tagged unions (`@is`, checked `as` casts, and exhaustive `match` with payload binders), nested value mutations on local places, stack and heap pointers `(alloc_id, byte_offset)`, pointer arithmetic (`ptr + k`, `ptr - k`), auto-dereferenced field/index places, and memory-backed slices (`Slice(T)`). Reads and writes on initialized local arrays and nested struct/array fields generate bounds checks and trigger loop havoc across loop-modified aggregates. Struct and tuple literals must initialize every field. Struct methods—both static and value-receiver `self` methods on concrete and generic types—use the same `requires`, `ensures`, `decreases`, summary, and dependency pipeline as free functions. Enum and union `match` expressions check each guarded arm and proof of exhaustiveness. A `Slice(T)` stores `(ptr, len)` backed by the unified memory model; slice parameters retain their real backing pointer and may alias other arguments. A nonempty length does not imply valid or initialized storage. Declare the bytes a function reads with a precondition such as `--: requires data.len == 0 or init_range(data.ptr, data.len)`. Fathom checks this contract at every call. Use `init(slot) and init(*slot)` when reading through a pointer to a pointer: initializing the slot and initializing its pointee are separate obligations.

`readable(place)` tests whether an index, field, or dereference can be read safely, without reading its value. It checks the applicable bounds, lifetime, alignment, initialization, and pointer provenance. For example, `--: requires readable(data[index])` lets callers establish only the element the function reads. Calls inside the place expression are unsupported.

## Struct invariants and ghost ownership

Put `--: invariant <condition>` at the top of a nominal struct. Refer to fields by name or through `self`. Fathom checks the invariant on literals, on direct field mutations outside the receiver's method, and at method boundaries. A pointer receiver may temporarily break its invariant, but every normal return must restore it. `--: raw` omits the entry assumption; `--: invalidates(self)` omits the exit guarantee. Ordinary calls still check the receiver invariant. Fathom rejects casts and interior pointer escapes that bypass these checks when it recognizes the affected invariant-bearing type.

Local proof code can declare `--: ghost pool: Region = Region.empty()` and `--: ghost carved: Carved = Carved.empty()`. A nominal struct may also declare ghost slots at the top of its body, for example `--: ghost pool: Region`. An initialized local binding of that type gets its own empty proof slots. Access them as `local.pool`. They occupy no runtime storage. Copying a runtime value does not copy its proof slots or transfer ownership.

- `--: ghost region_acquire(pool, p)` moves a live, locally owned heap allocation into the pool. `region_release(pool, p)` returns ownership so it can be freed.
- `region_contains(pool, p)` and `region_alive(pool)` are Boolean expressions for checking membership and liveness.
- `--: ghost carve_range(carved, pool, p, n)` checks that the byte range fits a live member and does not overlap any previous carve in that mask. `reset_carved(carved)` clears the mask and permits reuse. It does not free storage or invalidate the runtime pointer.
- `--: consumes_region(pool)` proves the pool is empty at that point. Returning with a live allocation still held by any pool is a memory leak, including when the pool's binding is already out of scope.

Ghost fields are available through named locals only. They are not carried through calls, returned records, aliases, or `self`; struct invariants cannot refer to them. Region updates inside loops and inductive proofs of linked ownership are unsupported.

The [slab allocator fixture](tests/user_custom_allocator.a) combines a verified receiver method that advances the allocation cursor with caller-local ghost ownership. The [negative fixture](tests/user_custom_allocator_bug.a) advances seven bytes for an eight-byte allocation; the second carve exposes the overlap.

## Loops

```abyss
count_down :: fn(input i32) i32 {
    --: ensures result == 0
    remaining := if input < 0 { 0 } else { input }
    while remaining > 0 {
        remaining = remaining - 1
    }
    remaining
}
```

For simple integer comparisons in a `while` guard, Fathom tries the distance between the operands as a rank and proves it decreases on every edge that takes another iteration, including `cont`. For unit-step counters with strict guards it can also infer bounds, checking them on entry and after each iteration. Guards can use immutable scalar fields such as a slice's length. Write `invariant` or `decreases` at the start of the loop body when you need to express a different property or termination argument. A `break` contributes an exit state. Built-in `Range.new(start, end)` loops use an implicit rank by default. A counterexample to a rank means that termination was not proved with that rank; it does not by itself show that the program runs forever.

## Unified memory model

```abyss
mem :: @import("std/mem")

read_back :: fn(value u8) u8 {
    --: ensures result == value or result == 0
    buffer := mem.malloc(1)
    if buffer == (0 as &u8) { ret 0 }
    *buffer = value
    --: assert alive(buffer) and init(buffer)
    answer := *buffer
    mem.free(buffer)
    answer
}
```

Fathom models stack and heap storage uniformly via `(alloc_id, byte_offset)` `Ptr` values and a `Mem` state opened for pointer parameters/returns, pointer dereferences, address-of expressions (`&x`, `&s.field`, `&arr[i]`), slices, and calls to `std/mem.malloc`, `std/mem.free`, or `std/mem.realloc`. Functions declare their mutation frame with `--: modifies <target>, ...` (`heap`, `*p`, `self`, `p.field`, `p[i]`, or `p[start..end]`) and may opt two mutable parameters into aliasing with `--: may_alias(p, q)`. At every call site and callee entry, Fathom assumes/proves pairwise byte-range disjointness (`disjoint_span_expr`) between modified targets and other pointer/slice arguments unless `may_alias` is declared.

The model tracks allocation failure, heap identity (`heap_owned`), linear ownership transfer (`owned` via `owns(p)` / `consumes(p)` / `owns(result)`), extent, base alignment, lexical stack lifetimes (marking stack allocations inactive upon block exit), byte-level liveness/contents/initialization, and a shadow pointer store preserving symbolic provenance across pointer stores. Contract expressions support unary `*p`, indexing `p[i]`, member access `p.field`, pointer casts (`0 as &T`, `p as &U`), `old(expr)`, `valid(p)`, `valid_range(p, count)`, `init(p)`, `init_range(p, count)`, `cap_bytes(p)`, `disjoint(p, q)`, and `disjoint_ranges(p, n, q, m)`. Every memory access proves non-nullness, liveness, overflow-safe byte bounds, ABI alignment (`@alignof(T)` within allocation alignment), frame containment, and per-field byte initialization on reads using compiler `LayoutCache` offsets. `free` and `realloc` additionally prove ownership, heap origin, and zero interior offset (`offset == 0`). Loops support `--: modifies <targets>` (inferring an unambiguous single static pointer target when omitted, while rejecting unframed dynamic indexed or multi-target writes and forbidding `malloc`/`free`/`realloc` inside loops) and preserve untouched memory via quantifier-free range framing. `&Self` method calls mirror compiler auto-addressing and auto-dereferencing cleanly, requiring explicit preconditions (`valid`/`init`) on `&Self` receivers.

Indirect calls, local nested functions, global initializers, custom iterators, floating-point arithmetic, external C layouts, and concurrent execution remain outside the proof model. Coverage is a report on analyzed functions and instances, not a certificate for executables, native dependencies, or the entire language.

`@trap()` is a defined runtime abort. Fathom requires it to be unreachable under the verified preconditions. A reachable trap refutes verification, including an abort on an allocation failure. Assertions after an unconditional trap cannot turn the function into a proof.

A zero-length `modifies` range permits no byte writes and does not require a live pointer. Nonempty ranges must fit in live, aligned storage. `init(p)` checks the complete typed representation, including pointer provenance. The byte-operation contracts in `std/mem.a` specify empty ranges and byte-by-byte effects; Z3 may still time out on the quantified loop obligations. The verifier does not certify the standard allocator or vector as a whole.

A `modifies` clause grants permission to write; it does not promise that a write occurs or that the affected bytes are initialized afterwards. Use a checked postcondition such as `ensures init(p)` when callers need that guarantee. A frame that overlaps any byte of a stored pointer can also change that pointer's provenance.

Use `fathom.verify(arena, path, source, executable, timeout_ms)` to check a source buffer or `fathom.verify_files(arena, paths, executable, timeout_ms)` to check a list of paths together. Report strings are allocated in the supplied arena. Call `report.destroy()` when done to release its coverage vector. Frontend errors retain the compiler's fatal behavior.
