---
name: abyss-fathom
description: Use or extend Fathom, the standalone Abyss proof checker for typed HIR and proof annotations.
---

# Abyss Fathom

Read the [Fathom guide](../../../pods/fathom/README.md) for annotation syntax, supported semantics, and commands. Use `abyss-lang` for Abyss syntax and `abyss-z3` for solver result semantics.

## Use Fathom

- Build with `./abyss b-fathom` or install it with the rest of the toolchain using `./abyss install`. Linux and Windows release bundles include Fathom; install Z3 separately.
- Run `fathom --coverage FILE` for per-function coverage, or `fathom --project --coverage DIRECTORY` to check a source tree in one compiler session. Both modes verify imported callees on demand; callers must establish their preconditions and cannot rely on unknown, refuted, or unmodeled external callees.
- Use `--timeout-ms MS` for the query budget or set `FATHOM_Z3` for a Z3 executable outside PATH. A nonzero exit means an obligation failed, analysis was incomplete, or the tool could not run.
- Start with typed code and ordinary guards. Add `--: requires` only for a real caller obligation and `--: ensures` for the intended return property. Parameters in `ensures` refer to their entry values. Use `--: assert` between statements; use `--: invariant` and `--: decreases` at a loop body's start when inference cannot establish the intended proof.
- Read each property independently. Logic is unspecified without a checked assertion or postcondition. Review unknown functions, uninstantiated generic templates, native dependencies and other excluded features before interpreting coverage. A counterexample is a witness against a modeled obligation; an unknown result furnishes no proof either way.

## Extend the proof model

- Reuse one `compiler/engine` for all requested files and imports. Keep the proof model outside the compiler. Recover annotations from each module's lexer gaps and associate directives and diagnostics with their defining file.
- Generate obligations from typed operations and guard each with its execution path. Model machine-width arithmetic with bit vectors, validate entry assumptions for consistency, and keep assertions separate from assumptions.
- Check `ensures` on every return; use entry parameter values and bind `result` to the actual return value. Prove `requires` at calls before inferring a small pure helper's result or using a checked postcondition. Never assume a precondition that was only suggested by a safety obligation.
- Direct recursion can infer a lexicographic rank over fixed-width integer parameters. For comparison-controlled loops, infer a distance rank and try inductive bounds for unit-step counters. Check inferred facts on entry and after iterations; solver failure must not turn a guess into an assumption. Reject other contract cycles.
- Analyze generic functions using the compiler's concrete monomorphization snapshots. Read caller arguments before switching to the callee snapshot, then restore the enclosing snapshot on return. Check each instance's annotations afresh. Never use one instance as proof of another or of the template.
- Keep arbitrary slices behind a valid-backing-storage assumption. Infer a function-local heap frame from typed allocation, free, and dereference operations. Track ownership by region and initialization by byte. Scale typed pointer indices by element width only after proving the entire access fits. Keep aliases and casts tied to region identity, and check for leaked live regions on every return.
- Reject unmodeled ownership, imports, and pointer operations unless an explicit sound model covers them. Carry unverified callee status to callers before reporting guarantees. Surface unsupported callables and keep the path guard on every generated obligation.
- Treat unsupported operations, malformed annotations, and solver failures or unknown results as unproved. Never count a solver error as a proof. On a satisfiable negated obligation, return the location and solver's concrete inputs.
- Run `./abyss test-fathom` against real Z3; set `FATHOM_Z3` if the executable is not on PATH. On Linux, the pod suite also checks the Fathom binary and runs proofs when Z3 is available. CI and Linux release verification require Z3. Cover a proved case, a counterexample, and an unsupported case when adding operations.
