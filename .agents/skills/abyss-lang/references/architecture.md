# Abyss Compiler Architecture & Codebase Layout

This reference outlines the internal design, compilation phases, central data structures, and directory conventions of the Abyss project.

---

## 1. Directory Structure

```text
abyss/
├── compiler/           # Self-hosting compiler frontend & backends
│   ├── main.a          # Compiler CLI entry point
│   ├── driver.a        # Compiler driver, pipeline orchestration & config
│   ├── engine.a        # Core compilation session state
│   ├── token.a         # Token definitions, TokenStream structure
│   ├── lexer.a         # Lexical analysis and byte lookahead
│   ├── modules.a       # Cached module resolution and source loading
│   ├── hir.a           # High-Level Intermediate Representation (HIR) nodes
│   ├── parser/         # Single-pass LL(1)/LL(2) + Pratt parser producing HIR
│   ├── typer/          # Type synthesis, unification, comptime & reflection
│   └── air/            # HIR lowering, ABI metadata and comptime
├── pods/               # Standard, library, and tool pods (managed by Sonar & toolchain)
│   ├── keel/           # AIR, CFG editing, host bindings and native targets
│   ├── core/           # Fundamental language primitives, slices, and reflection
│   ├── std/            # Standard library (fs, allocator, string, path, collections, etc.)
│   ├── json/           # Official JSON parser pod
│   ├── simd/           # Generic SIMD vector primitives and vectorized math
│   ├── sonar/          # The Sonar package manager (self-hosted pod)
│   └── fmt/            # Opinionated code formatter and syntax engine
├── tests/              # Compiler test suite (01..70, errors/, comptime, unit)
└── scripts/            # Test and multi-generation bootstrap scripts
```

`pods/fmt/syntax/` tokenizes source without losing whitespace or comments. `parser.a` keeps significant line breaks and distinguishes trailing comments from standalone ones. `formatter.a` builds layout groups, and `layout.a` measures and renders them. Keep raw string bytes intact. When the formatter cannot parse a source, return the original bytes. Verify a second formatting pass and run `./abyss test-pods` for native and VM formatter coverage.

---

## 2. The Compiler Pipeline

The compilation process flows through sequential, well-defined phases:

```text
Source Files (.a)
       │
       ▼ [Lexer]
TokenStream
       │
       ▼ [Parser]
HirTable, file declarations and lexical scopes
       │
       ▼ [Typer]
On-demand module loading, type checking, unification, comptime and typed iteration
       │
       ▼
    Typed HIR
       ▼ [Shared AIR lowering]
   Keel AIR
       ├── Direct interpretation (cmpt and ./abyss r)
       ├── C99 emission
       └── Machine image → ELF or JIT execution
```

---

## 3. Core Subsystems

### 1. `Parser` (`compiler/parser/`)
- Hand-written recursive-descent + Pratt parser: single-pass `O(n)`, zero backtracking, no module-level global state.
- Lookahead is hard-locked to `k <= 2` via `peek_next` (no `peek_at`, zero 3-token lookahead). ~97% of decisions use `peek()` alone (`LL(1)`); only two `peek_next` sites remain: `begins_declaration` (`ident` followed by `:` / `::`) and `.` in type position (checking for `.{` / `.(` / `.[`).
- Declarations, destructuring, and `match x in value` use cover-grammar left-factoring over Pratt operands; newlines act as implicit statement separators (`at_line_break`).
- No Go/Rust `no_struct_literal` flag is needed because literals use `.{}`. `if`, `while`, and `for` require braced `{ ... }` bodies, eliminating horizontal whitespace sensitivity on `.`; `else` accepts `else expr`, `else if cond { ... }`, or `else { ... }`.

### 2. `Nexus` (`compiler/nexus/nexus.a`)
Nexus holds the state of one compilation. `visibility.State` owns module roots and exports. Each HIR list has stable arena storage. Symbol IDs always refer to real symbols. Every valid symbol ID can use all 32 bits except the reserved `.none` value.

The parser records a return's owner directly. Generic calls and typed iteration reuse HIR with distinct typed frames. Local function lowering uses the frame's typed node for identity. Constant and nominal specialization tables compare all argument words on hash hits. Keep the call target index keyed by symbol, concrete signature, template signature, owner and enclosing typed frame. Reindex when a signature resolves. AIR declaration and call lowering share `runtime_arg`. The interpreter and native bridge live under `pods/keel/host`. Each AIR module caches metadata by source file and type to keep visibility checks local to the caller.

- **String Interner**: Deduplicated string pool returning `u32` symbol IDs.
- **Tokens**: A stream stores one contiguous vector of token records. AbyssLS owns its cached copies.
- `HirTable` stores a dense array of `Node` records. Source spans, method owners and branch owners belong to the source node. Resolve slots, symbols, operand rewrites and constants through `facts(id)`, which searches active typed bodies before the default record. Use `db.get_slot`, `db.new_slot` or `db.ensure_slot`. Restore the previous body on return. Do not retain node pointers across HIR growth.
- File metadata lives in `db.files`, external declarations in `db.foreign` and the monomorphization index on the symbol. Keep secondary indexes for lookups by other keys. Argument parsing uses a mark on the shared scratch stack and commits the finished list to arena storage.
- **Function signatures**: The list pool stores parameters followed by a separate list of compile-time pattern bindings. Use `get_list` on the function's left field for parameters and `signature_bindings` for captures. Captured names resolve through ordinary lexical symbols to their declaration. The parser passes the binding collector only through the signature pattern.
- `TypeStorage` keeps kind, flags, payload and collision link together. `children(ty)` borrows type storage for a read-only iteration. Function parameters precede the result. Records yield field types in stored order. Inference and visibility handle nominal creator arguments explicitly. Share `record_layout` across tuple and named record constructors.
- **Diagnostics**: A lazy flat buffer of file IDs, byte spans, and message data. The lexer and parser record errors without rendering them. Recovery keeps a failed declaration's name with an error HIR node; the typer uses the error type to stop checking dependent declarations without repeating the error. Read `nexus.diagnostics` after building an entry and gate AIR lowering on an empty buffer. The CLI renders the buffer to stderr once: a minimal hairline format with dimmed context and red inline highlight on color terminals (falling back to a plain underline row when color is disabled), or compact color-free key-value records via `render_verbose` when `--verbose` is passed.
- **Language server**: `pods/abyssls` calls `Engine.build_entry` directly. Supply a slice of module source overlays for unsaved buffers, and use Nexus symbol and type metadata for editor queries. Use `diagnostics.format_message` for CLI-compatible text; convert byte spans to UTF-16 positions at the protocol boundary.

### 2. Module Loading (`compiler/modules.a`)

- The normal parser registers all declarations in a loaded file and releases its tokens afterward.
- The typer resolves `import` expressions and looks up members by the receiver's namespace type.
- Normalized paths, file symbols, and namespace types are cached per compilation.
- Declarations are typed on demand, so files can refer to each other. The engine loads the core and std preludes before type checking the entry file.

### 3. `Typer` (`compiler/typer/`)
- Bidirectional Hindley-Milner-inspired type inference and constraint unification (`unify.a`).
- `pods/core/compiler.a` declares the in-process service contract and aliases. The engine installs typed service symbols by reflecting the contract. The prelude exposes the module and short names. The parser sees ordinary calls. `typer/fn.a` dispatches by resolved type to `typer/services.a`. Use the original HIR call for paths and positions. Keep derived operations and descriptor methods in core.
- `typer/reflection.a` checks reflected targets and field keys. The same visible field order drives numeric indexing, descriptors and typed field loops. The descriptor cache belongs to Nexus and is keyed by source file and type. Host arrays use host pointer sizes. Emit descriptor pointer arrays using the target layout, including the 4-byte stride on wasm32. Verify both WASI compilation and execution with the browser shim. Nexus supplies type names and declaration-order fields to both the typer and the language server. `air/layout.a` packs and reads compile-time reflection values.

### 4. Backends
- **Keel C99** (`pods/keel/target/c99.a`): Emits C99 directly from AIR, using labels, SSA temporaries, and parallel copies for block arguments.
- **Native emission** (`pods/keel/target/x86_64.a`): A bounded scan of AIR assigns registers to scalar values and stack slots to spills and wide values. The emitter implements System V calls and callbacks and produces a flat machine image. The Linux object adapter adds startup code and writes ELF; use `--hosted` to link with system startup and libc. Header-derived layouts and constants come from Keel's Linux glibc metadata.
- **Keel JIT** (`pods/keel/target/jit.a`): Loads the same machine image on Linux x86-64 without an external linker. Use `Bindings.register` for host function addresses, `Loaded.lookup` for native guest exports, and `function` with the matching ABI signature to call them. Keep images alive during symbol lookup and mappings alive during guest calls. The compiler's interpreter adapter accepts the same registry and can expose guest functions through libffi callbacks. OS executable memory is provided by `std/sys/executable`.
- **Keel AIR interpreter** (`pods/keel/target/interp.a`): Executes AIR directly, storing registers by SSA value and transferring block arguments together. Use `Machine.new` for self-contained AIR or `Machine.with_foreign` to inject host bindings. Keel keeps those bindings in `pods/keel/host`. Abyss keeps compile-time evaluation in `compiler/air/eval.a`, where simple HIR expressions fold directly and the rest lower at `-O0`.

Keel (`pods/keel`) owns AIR storage, construction, dumping, execution, and native emission. It has no compiler imports. The frontend adapter in `compiler/air/lower.a` builds functions through the Keel entry module. Call `block()` for an empty signature, `block_with_params(types)` for a typed signature, and `begin(block)` to emit its body. Use `jump` and `branch` for edges without arguments, or their `_with_args` variants for slices of values. The caller destroys the finished function.

AIR keeps its SSA graph separate from instruction order. `Block`, `Inst`, `Val`, and `Edge` handles stay stable through unrelated edits. The layout keeps links in flat tables so inserting, moving, and unlinking an instruction does not shift its neighbors. Block parameters are values; terminators have no result. Keel tracks operand uses, including edge arguments, so `replace_uses` visits only the affected uses. `remove` rejects an instruction with a live result. `retarget` checks an edge's argument types and arity. Passes are responsible for preserving dominance and restoring a terminator if they remove one.

`./abyss test air` uses `scripts/air_dump.a` to lower checked source files and their
runtime dependencies into Keel programs and verify the resulting AIR.
Keel owns function bodies, declarations,
static data, and symbol IDs. AIR values have fixed widths; the frontend lays out
aggregates as byte storage and passes them by address. Mutable locals use stack slots;
expression joins pass SSA values as block arguments. The frontend supplies ABI
signatures and target header references explicitly. Keel uses them for ABI
wrappers and resolves layouts in the selected backend.

The checker calls `require_address` when a place needs storage. Lowering keys a local by its symbol and checks the owning AIR function. `LayoutCache` holds a stable, arena-backed entry for each requested type. Reuse its shape, field positions, niche, union plan and ABI key. Re-entry into an unfinished value layout is a cycle. Keep native header field access dynamic.

Local optimization can run on up to four workers for 256 or more functions on threaded hosts. Keep scratch state private, join before inlining and pruning, and preserve output order. Summary profiling follows the normal path. Detailed profiling is serial. Compare the same input, target and optimization level. The benchmark checks output digests and reports workspace source size separately from all imported inputs.

Keel runs its shared native in-place optimization pipeline from `pods/keel/opt`
before emission and AIR dumps (`pipeline.a` iterates passes to a bounded fixed
point without cloning the IR). `cfg.a` simplifies control flow by pruning
unreachable blocks, folding constant or identical branches, removing invariant
or single-valued block parameters, threading pure jumps, and merging straight-line
blocks. `mem2reg.a` promotes exact-width scalar slots with direct loads and
stores, adding parameters where incoming values meet while keeping existing
instruction and value handles stable. The builder and `fold.a` fold integer
constants through 64 bits, integer casts, and floating-point negation. `dce.a`
eliminates dead instructions via mark-sweep, removes write-only stack slots,
and prunes unreachable program declarations. `-O0` skips builder folding and all
optimization passes. `-O1` adds local optimization without inlining; `-O2` enables
inlining, and `-O3` increases the inlining budget.

Use `abyssc b --profile main.a main.c` for phase timings. `pods/keel/profile.a`
records wall time in flat counters shared by the compiler and Keel. Exclusive
time belongs to the active phase; nested imports and compile-time work are
charged independently. `./abyss bench` collects baseline timings separately
from detailed profiles and keeps raw runs and daily records under `benchmarks/`.

---

## 4. Stability & Bootstrap Invariants

1. **Abyss Runtime Sources:** C output is generated from the lowered program and the target runtime modules. Keep runtime implementations in Abyss and use `extern` for C ABI declarations and exports. The WASI executable includes an Abyss entry point and heap and links without a C runtime.

2. **Fixed-Point Bootstrap Guarantee:**
   - Any compiler change must be self-hosting and bit-identical. Keep prior compiler transitions buildable through the feature probes in `scripts/seed_compile.sh`. A seed without services or field iteration needs the recorded Git history.
   - `abyssc -> gen_1 -> gen_2 -> gen_3`: The C output generated by `gen_2` must match `gen_3` bit-by-bit (SHA-256 hash equality).
   - Linux x86-64 then bootstraps via ELF starting from the C-built compiler. ELF generations must emit byte-identical objects. The final ELF-built compiler runs the shared fixtures through the VM, C99, and ELF.
   - Verified via `./abyss bootstrap` or `./abyss promote`.

3. **Zero Memory Leaks in Arena Phases:**
   - Compilations allocate via phase-bounded arenas. Always verify that temporary buffers are properly freed or arena-scoped.

---

## 5. Linear Decoupled Pipeline & Database Ergonomics

1. **Zero Lowering-to-Typer Callbacks:**
   - The compiler pipeline is strictly one-way: `Lex -> Parse -> Typer / Monomorphize -> Lower -> Codegen`.
   - Lowering must NEVER call back into the Type Checker (`tyck_mono_function`) or cast `db as &Engine`.
   - The typer checks each monomorphic function into its own typed body. The body shares source HIR IDs and keeps instance-specific slots, constants, rewrites, and selected call targets. Lowering selects that body in constant time and reads its lowering facts without replaying changes into the template.

2. **Per-Symbol Template Re-Entrancy Tracking:**
   - Compile-time expressions can request nested specializations on demand. The active typed body is restored when checking or lowering returns to its caller.
   - Re-entrancy guards track individual template symbols (`is_sym_mono_resolving(sym_id)`) while the specialization queue drains.

3. **Nexus Ergonomic Helpers:**
   - Use unified database primitives:
     - `db.bind_type(slot, ty)`
     - `db.union(s1, s2)`
     - `db.ensure_slot(id)`
     - `db.type_error(id, msg)`
