# Architecture

Abyss is a self-hosted compiler. It lowers typed HIR to Keel AIR for interpretation, JIT execution, C99 emission, and ELF object emission.

---

## 1. From Source to Program

```
   main.a + imported modules
              │
              ▼
        lexer → parser
              │
              ▼
   HIR tables (u32 ids, flat arrays)
              │
              ▼
   modules + symbols + type unification
              │
          Keel AIR (SSA)
              │
      ┌───────┼───────────┐
      ▼       ▼           ▼
   interpret  C99    machine image
                     ┌────┴────┐
                     ▼         ▼
                    ELF       JIT
```

1. **Lex and parse.** Each resolved file is tokenized and parsed into HIR nodes. Modules are parsed on demand, so a program only pays for what it imports.
   The recursive-descent parser uses Pratt parsing for expressions. It consumes tokens in order and writes HIR directly. Each argument list saves a position in the parser's scratch stack and copies its finished range to stable storage. A nested call can reuse the same stack without overwriting its caller's arguments. Control-flow headers require braced bodies. A struct literal begins with `.{`, so a condition can contain one without ambiguity.
   Structs, tuples and arrays share a layout for literal and pattern nodes. Each stores optional field names, an ordered list of children and an optional type qualifier. Tuple positions and array indices come from the order of the children. Only structs store field names in the syntax tree. Destructuring declarations, assignments, loop variables and match bindings use the same pattern checker and AIR projections.
2. **Resolve modules and symbols.** `import` resolves a compile-time path to a file, which gets one module identity per compilation. Top-level declarations become members of a namespace value. Preludes (`core/prelude`, `std/prelude`) are loaded first so their names are available everywhere.
3. **Type-check.** Bidirectional unification infers types, resolves generics, and monomorphizes concrete instantiations. A leading dot leaves the receiver open until the expected type is known. The checker propagates expected types into arguments, results and aggregate elements. It retries unresolved receivers at the end of each checked range. Each generic specialization resolves its own receivers. Match bindings are typed before their arm bodies during the same traversal. Errors point at the offending source location.
4. **Execute or emit.** One lowering builds AIR basic blocks and SSA values. Keel interprets those blocks, emits C99, or encodes machine code for an object file or in-process execution.

The runtime entry point is emitted by the compiler, not written by hand: hosted native builds route through `std/sys/process`, standalone WASI builds through `std/sys/start`, and both are ordinary Abyss source in `pods/std`.

### Compiler services

[Core](../../pods/core/compiler.a) owns the service enum, arities, numeric widths and public aliases. At startup the engine reads this contract through reflection. It installs typed symbols in the compiler module and exposes that namespace to the [prelude](../../pods/core/prelude.a). This is an in-process interface. A compilation owns its state and needs no daemon or external ABI.

The parser builds the same call node for every callee. Name resolution, aliasing and shadowing happen before the checker looks at the callee type. A service type carries the operation identifier. [The service adapter](../../compiler/typer/services.a) receives the original call node, so a relative path, source position or diagnostic has a lexical file and span. Services have no runtime function address. Operations such as copying bytes, reading a union tag and trapping lower directly to AIR.

The checker and AIR lowering share one descriptor cache in Nexus. Type-level field selection and typed loops use the same visible fields as reflection. A typed field loop binds a constant name and type in each specialization. Runtime traversal uses [core methods](../../pods/core/reflection.a) on a descriptor. These methods can evolve independently of the parser and the service adapter.

## 2. Data-Oriented Compiler Core

[Nexus](../../compiler/nexus/nexus.a) owns the state of one compilation. A 32-bit ID indexes a record. The largest `u32` is reserved for an absent ID. The compiler uses `no_id` for raw indices and `.none` for typed IDs.

| Key | Record | What it owns |
| --- | --- | --- |
| File | `SourceFile` | Path, source text, interned path key and module identity |
| HIR expression | `Node` | Syntax, source span, control-flow and method ownership, default typing facts |
| Active body and expression | `TypedNode` | Slot, symbol, constant, rewritten operands, branch selection, call target and coercion |
| Symbol | `Symbol` | Declaration, resolution state, address requirement and specialization index |
| Type | `Type` | Kind, flags, payload and link for hash collisions |
| Unification slot | `Slot` | Parent, rank, origin and type |

`HirTable.facts(id)` looks for the innermost active frame covering the expression, walks its parents and falls back to the source node. A specialization shares syntax with its template. A record constructor only needs a frame through its field types. Method bodies are checked separately. Nested specializations restore the caller's frame. Child lists live in stable arena storage.

The call target index uses the original symbol, concrete and template signatures, owner type and enclosing frame. Resolving a signature updates that index. The specialization queue advances past completed entries. Nominal and constant instantiations compare all argument words on hash hits.

`TypeStorage.children` iterates element types, field types, union members or a function's parameters followed by its result. Inference, visibility and ABI checks share that order. Each pass decides how to handle nominal boundaries, creator arguments and cycles. The type checker builds ordinary records, tuples and specialized records through the same field layout routine.

The checker marks the underlying symbol when a write, explicit address or receiver adjustment needs storage. Lowering reads the mark directly. A local binding carries the owning AIR function so a previous function's SSA value cannot leak into a later one.

Each AIR module has a target-specific layout cache indexed by type. The first request for a record calculates alignment, size and field offsets together. Nominal wrappers reuse the base layout. Re-entering an unfinished value layout diagnoses an infinite size. Pointers have a fixed size and terminate that walk. ABI declarations, niche selection and union plans reuse these entries. C header types retain their native field indices.

The parser records the enclosing function for each `ret`. A `for cmpt` body shares its HIR across iterations. Each index or field gets a typed frame with its own constant values, types and local functions. Lowering emits the frames in order. Specialization never feeds strings back into the parser.

Nexus holds diagnostics as file IDs, byte ranges, and message data. The lexer resumes after invalid tokens; the parser skips a malformed declaration and keeps its name as an error node. The typer marks failed declarations with an error type so references to them do not repeat the original error. It still checks independent declarations.

The CLI prints the collected diagnostics to standard error using a minimal hairline layout that dims surrounding source lines and highlights the offending span in red when terminal color is enabled. Without color, it adds a plain underline row so column positions stay clear. Pass `--verbose` to emit compact, color-free, high-signal text records with exact spans, byte offsets, types, surrounding lines, and notes optimized for AI agents and scripts. If there are frontend errors, the compiler exits with status 1 before lowering the program. Tools that embed the compiler can read `engine.nexus.diagnostics` directly.

`abyssls` feeds document edits into the same frontend through its source and tokenizer interfaces. The server owns the source and token caches. It retains analyzed snapshots for open documents and records the import candidates consulted by each snapshot, including missing files. Edits and file watcher events invalidate the snapshots that may observe them. Hover and definition use a name index built once per snapshot. Completion probes use separate snapshots.

## 3. Direct Execution and Comptime

`abyssc r main.a` parses, type-checks, lowers to AIR, and runs in one process. The register file is indexed by SSA value. Branches copy incoming block arguments in parallel, and repeated calls reuse frame storage.

During type checking, simple scalar expressions fold directly from HIR. Other compile-time expressions lower to unoptimized AIR, share the functions already lowered in that compilation, and execute with host layout and foreign calls. Native emission uses the selected target layout. Supported `extern` declarations call into the host through the runtime binding layer; C header expressions require native emission.

Nexus shares reflection descriptors by source file and type. Creating a descriptor registers it before visiting child types, so a pointer back to the same type terminates the walk. The file key keeps field visibility local to the caller. Treat the descriptors as read-only, including during compile-time execution. Host storage uses host pointers. Lowering a descriptor array uses the target pointer stride, which is four bytes for wasm32.

When starting with an older seed, `scripts/seed_compile.sh` probes the required language features. It builds intermediate compilers from the recorded Git revisions when necessary. Use a checkout with that history or a seed supporting both compiler services and typed field loops.

The interpreter host and foreign call adapters live in `pods/keel/host`. Abyss keeps source semantics, reflection, type layout and ABI decisions in `compiler/air`.

Programs that build AIR directly can import `pods/keel/target/interp` and create a `Machine.new(&program)` without the Abyss frontend. Call `run(symbol, args)` for a function or `run_program(args)` to run the initializer followed by the entry point. Use `Machine.with_foreign` to supply a host callback. Destroy the machine before destroying its program. The ABI and pointer layout of interpreted AIR must match the host.

On Linux x86-64, `abyssc r --jit main.a` emits machine code, resolves symbols, and calls the entry point in process. `--profile` reports emission and loading separately; guest execution is outside the compiler timing. The default `--interp` remains available on all supported run hosts.

For embedding, use `jit.compile(&arena, &program)` to build an image, then `jit.load(&image, &bindings)`. Register host function addresses by symbol name with `jit.Bindings` or supply a resolver. Use the loaded code's `lookup(&image, name)` to get an exported function address and `jit.function(Signature, address as &u8)` to call it with the matching native ABI. An embedder runs the initializer, if present, before calling guest functions. Keep the mapping alive while any function pointer can still be called, and keep the image alive while looking up symbols. Each load has its own writable globals.

## 4. Keel Backends

`abyssc b main.a out.c` emits one portable C99 translation unit. Compile it with any supported C compiler:

```sh
abyssc b main.a out.c
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O3 out.c -o program
```

Hosted targets use standard C99 declarations and standard library calls. WASI import declarations use compiler attributes (`__attribute__((import_module(...), import_name(...)))`), which is exactly how `clang` marks wasm imports.

Keel emits labels and jumps for basic blocks and uses C temporaries for SSA values.
On each edge, it saves incoming arguments before assigning block parameters so
that a loop can safely swap two values.

Both native output paths and the JIT use the same AIR optimizations. Keel simplifies control flow
(pruning unreachable blocks, collapsing trivial branches, simplifying invariant
block parameters, threading jumps, and merging straight-line blocks), promotes
local scalar stack slots to SSA values (carrying changing values through branches
and loops as block arguments), and reuses equivalent expressions within a block.
The AIR builder folds fixed-width integer expressions when it can. After
promotion, Keel folds newly exposed constants and recognizes rotates. It marks
live values and stack writes together, then removes dead instructions and block
arguments. Slots with escaping addresses or incompatible memory accesses stay in
memory. Keel revisits the CFG when these changes expose new simplifications and
limits the amount of code copied by inlining. Short, side-effect-free integer
branches can inline as value selections.

For programs with at least 256 AIR functions, supported threaded hosts distribute local optimization across up to four workers. Each worker owns a workspace and edits disjoint functions. A failed spawn runs its batch on the calling thread. All workers finish before inlining and again before pruning. Small programs and hosts without threads run serially.

Use `-O0` to skip builder folding and optimization passes, `-O1` for local and CFG optimizations without inlining, `-O2` for the default native pipeline, and `-O3` for larger inlining budgets. Direct runs default to `-O0`. Comptime always uses unoptimized AIR when it needs the interpreter. Use `./abyss bench --target elf -O0` to measure native emission at that level.

Keel's AIR dump functions print function bodies as basic blocks and SSA values,
along with globals and external declarations. The compiler's AIR regression
tests use these functions to inspect optimized programs.

On Linux x86-64, Keel can also write a relocatable ELF object directly. Try it
with this `main.a`:

```abyss
main :: fn() i32 { 42 }
```

```sh
abyssc b --target linux --arch x86_64 --emit-obj main.a main.o
ld -o main main.o
./main
echo $?
```

The program exits with status `42`. Keel encodes machine instructions and
relocations itself. Its entry point calls `main` and exits through a Linux
system call, so this program links without an assembler or libc.

For programs that use libc or the hosted standard library, emit a hosted
object and link it with the system runtime:

```sh
abyssc b --emit-obj --hosted main.a main.o
cc -no-pie main.o -lm -pthread -o main
```

The `cc` command only links; the input is already machine code. The backend
allocates registers directly from AIR, using flat tables and a bounded scan.
Short-lived scalar values use registers, selected values carried between
blocks use callee-saved registers, and wide values and spills use stack slots.
The backend supports integers through 128 bits, floating point, indirect
calls, and System V argument and return conventions.
Some wide integer operations need compiler runtime helpers. Use `--library`
to emit exported functions without a program entry point. The ELF backend
knows the glibc layouts and constants used by the standard library. Use C99
for arbitrary C header layouts and constants, or for other platforms.

The CPU emitter produces a flat machine image containing text, data, symbols, and relocations. The ELF writer serializes that image, while the JIT applies relocations directly in memory. For calls beyond x86-64's relative branch range, it uses short stubs with full-width targets. The Linux memory layer makes text read and execute only after linking; writable globals remain in non-executable pages. CPU encoding and calling conventions, the object format, and OS memory allocation are separate parts of the backend. A new platform needs its own ABI or loader where those contracts differ; Windows JIT and other CPU targets are not implemented.

### Measuring compiler changes

Run `./abyss bench --runs 9 --warmup 2 --profile-runs 4` from the repository root to measure a self-build to C99. Compile time covers the compiler's work. Process time also includes startup and shutdown. The default benchmark stops after writing C. Use `--target elf` to measure object emission and report hosted link time separately.

Timing samples use `--profile=summary` and the normal optimizer. Detailed samples use serial optimization because phase timing and allocation accounting share one active phase. Use those samples to locate expensive work. Their phase times do not add up to the parallel wall time. The runner compares output digests outside the timed interval. Each JSON record distinguishes the input and its imports from the workspace's `compiler/**/*.a` footprint and the measured executable. With `--compiler`, the selected binary can come from another revision.

## 5. Self-Hosting and Fixed-Point Determinism

The compiler compiles itself:

$$\text{abyssc}_{G_1}(\text{main.a}) \rightarrow G_2 \qquad \text{abyssc}_{G_2}(\text{main.a}) \rightarrow G_3$$

Bootstrap verification checks that generation two and generation three
produce byte-identical C source. On Linux x86-64 it then runs an ELF bootstrap,
starting with the C-built compiler and checking that the ELF-built compilers
emit byte-identical objects. It then runs the compiler under the JIT at
`-O0` and `-O2` and requires the same C and ELF outputs.

On Linux x86-64, the test runner compares shared output and diagnostics
across the interpreter, C99, ELF, and JIT. The quick suite runs JIT
output fixtures at `-O0` and `-O2`; the full suite runs them at every
optimization level. Native integration tests also cover foreign calls,
thread failures, and JIT mapping lifetime and page permissions. Other
hosts and Windows under Wine report JIT as skipped.

## 6. Zero-Dependency Bootstrap

How do you build a self-hosted compiler on a machine that does not have the compiler yet?

Every release ships standalone C sources in an `abyss-bootstrap-c` bundle. On any machine with a basic C compiler:

```sh
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O3 -fomit-frame-pointer bootstrap-linux-x86_64.c -o abyssc
```

That binary is then used to build the real compiler from source. For older seeds, `scripts/seed_compile.sh` probes typed iteration and builds a temporary transition compiler from the pinned Git revision if needed. That path requires a checkout with the corresponding history. No package manager, no external libraries, no prebuilt binaries required.

---

[Next: Whirlwind Tour →](../02-quickstart/whirlwind-tour.md)
