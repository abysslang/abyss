---
name: abyss-fathom
description: Use or extend Fathom, the standalone Abyss proof checker for typed HIR and proof annotations.
---

# Abyss Fathom

Read the [Fathom guide](../../../pods/fathom/README.md) for annotation syntax, supported semantics, and commands. Use `abyss-lang` for Abyss syntax and `abyss-z3` for solver result semantics.

- Reuse `compiler/engine` for parsing and typing. Keep the proof model outside the compiler. Recover annotations from lexer gaps so strings, including multiline strings, cannot become directives.
- Generate obligations from typed operations and guard each with its execution path. Model machine-width arithmetic with bit vectors, validate entry assumptions for consistency, and keep assertions separate from assumptions.
- Treat unsupported operations, malformed annotations, and solver failures or unknown results as unproved. Never count a solver error as a proof. On a satisfiable negated obligation, return the location and solver's concrete inputs.
- Run `./abyss test-fathom` against real Z3; set `FATHOM_Z3` if the executable is not on PATH. Cover a proved case, a counterexample, and an unsupported case when adding operations.
