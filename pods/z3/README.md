# Z3

The `z3` pod sends SMT-LIB scripts to the Z3 executable and returns their results. On Linux, put `z3` on `PATH` or choose an executable with `Solver.new().at("/path/to/z3")`. The pod does not link against Z3. It supports hosted C99, ELF, and JIT; the Abyss interpreter does not support the native headers used by this transport. The transport returns `ErrorKind.unsupported` on other operating systems.

Add the pod as a Sonar dependency or pass `--map z3=pods/z3` from the repository root to compile the example:

```abyss
z3 :: @import("z3")
Arena :: @import("std/allocator").Arena

main :: fn() i32 {
    arena := Arena.new(4096)
    solver := z3.Solver.new().with_timeout(2000).with_wall_timeout(5)
    outcome := solver.prove(
        &arena
        "(declare-const length Int)\n(assert (> length 0))"
        "(>= length 1)"
    )
    exit_code := if @is(outcome, z3.Proof) and (outcome as z3.Proof) == z3.Proof.proven { 0 } else { 1 }
    arena.destroy()
    exit_code
}
```

| Method | Input and result |
| :--- | :--- |
| `solver.run(arena, script)` | Runs an arbitrary script. Returns `Reply \| RunError`. |
| `solver.check(arena, prelude)` | Appends `check-sat`. Returns `Status \| Reply \| RunError`. |
| `solver.check_assuming(arena, prelude, literals)` | Appends `check-sat-assuming`. Pass the literals without the enclosing list, for example `"enabled (not disabled)"`. Returns `Status \| Reply \| RunError`. |
| `solver.prove(arena, prelude, claim)` | Asserts the negation of one Boolean term and checks satisfiability. Returns `Proof \| Reply \| RunError`. |

Every call starts a fresh Z3 process. Use one `run` call for a batch with shared declarations and `push`/`pop`. Raw scripts can use any command accepted by your Z3 executable, including model and value queries, unsat cores, proof terms, tactics, optimization, and Horn clauses. For example:

```smt2
(set-option :produce-models true)
(declare-const offset (_ BitVec 16))
(assert (bvugt offset #x0010))
(check-sat)
(get-value (offset))
```

`Reply` contains the exact stdout and stderr, the exit code, and any terminating signal. `Reply.status()` accepts a successful transcript containing exactly one satisfiability status. The typed helpers expect a prelude containing declarations, options, and assertions that produce no output. They return the original `Reply` if the solver fails, emits unexpected output, or exits before the appended query completes. `RunError` carries the transport failure and its OS error code when available. Reply text lives in the supplied arena.

`with_timeout` forwards Z3's soft timeout in milliseconds; `with_wall_timeout` forwards its hard process timeout in seconds. Zero leaves the corresponding flag unset. A timeout can yield `unknown` or an unsuccessful reply. The wrapper passes scripts to Z3 as input and does not invoke a shell to interpret them. Use trusted scripts and executables; this wrapper does not sandbox Z3 or enforce output limits.

`Proof.proven` means the negated claim was unsatisfiable **under the supplied assumptions**; inconsistent assumptions can make any claim vacuously true. `Proof.counterexample` means the negated claim was satisfiable; use `run` to request the actual model. `Proof.inconclusive` means Z3 returned `unknown`. A future verifier must generate sound constraints and preserve the distinction between proof, counterexample, and missing evidence.

Run `./abyss test-pods` to exercise the pod. The integration cases run when `z3` is on `PATH` or `ABYSS_TEST_Z3` points to it.
