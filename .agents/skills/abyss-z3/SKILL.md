---
name: abyss-z3
description: Use or maintain the Abyss Z3 pod, write SMT-LIB queries, and interpret solver results for proof obligations.
---

# Abyss Z3

Read [the pod guide](../../../pods/z3/README.md) for the API, supported targets, and an example. Use `abyss-lang` for Abyss syntax and idioms.

- Use `Solver.run` for arbitrary SMT-LIB, including batches, models, proofs, cores, and optimization. Each invocation is independent; keep dependent commands in one script.
- Use `check` or `check_assuming` for a single satisfiability query and `prove` for validity under supplied assumptions. Keep the prelude silent and pass one Boolean term as the claim. Raw scripts and solver executables must be trusted.
- A proof obligation succeeds only when the negated claim is unsatisfiable under the modeled assumptions. A satisfiable result can supply a counterexample model; `unknown`, timeouts, transport errors, and malformed replies furnish no proof. Check assumption consistency separately when vacuous validity would hide a modeling mistake.
- For verification, choose sorts that match the program semantics. Use bit vectors for wrapping fixed-width arithmetic; mathematical integers do not wrap. Model bounds, lifetimes, aliasing, and host or foreign-call assumptions explicitly before drawing conclusions about memory safety.
- Run `./abyss test-pods`; set `ABYSS_TEST_Z3` to a Z3 executable to require real solver coverage. Update the pod guide when the public API or transport changes.
