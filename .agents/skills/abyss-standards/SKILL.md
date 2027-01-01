---
name: abyss-standards
description: >-
  Authoritative standards for Abyss language evolution, community tone, release engineering conventions,
  and structured release note specifications. Activate this skill whenever drafting release notes,
  creating release announcements, structuring changelogs, or standardizing community documentation.
---

# Abyss Engineering & Release Standards

This document establishes the project standards, community communication guidelines, and release engineering specifications for the Abyss programming language.

---

## 1. Core Philosophy & Project Identity

Abyss is built upon five inviolable design principles:
1. **Zero Runtime Overhead & Zero Bloat**: Emitted binaries contain only the exact code, structs, and symbols needed. No runtime metadata or background machinery is bundled unless explicitly invoked.
2. **Deterministic & Bit-Identical Reproducibility**: Compiler self-hosting must always reach a verified multi-generation fixed point where subsequent compilation rounds generate bit-identical C source code.
3. **Pure Compile-Time Evaluation (Comptime)**: Use `cmpt`, typed `for cmpt` iteration and constant field selection for metaprogramming and reflection. Source text stays data. Explicit runtime use of `info` includes only the requested type information.
4. **Transparent Bootstrap**: The entire compiler can bootstrap from clean, standalone ISO C99 on any standard platform without needing external binaries.
5. **Orthogonal Simplicity**: Features remain orthogonal, explicit, and expression-oriented. Show compiler services as ordinary calls such as `import("std")`, `info(T).size` and `source_location()`. Use `for cmpt .(name, ty) in T` for visible fields. Keep examples, grammar, editor queries, prelude exports and bootstrap compatibility checks in sync when the contract changes.

---

## 2. Repository & Development Standards

- **Source Code Cleanliness & Documentation**:
  - Keep code self-documenting, clean, and unambiguous. Short **English implementation comments (`--`)** are allowed only where genuinely necessary to clarify non-obvious logic or invariants — avoid noisy, redundant, or cluttered comments.
  - **Public API doc comments** are encouraged and expected when developing or updating libraries with public APIs (such as `core`, `std`, and published pods): write concise, clean **English Markdown** using `--!` for module-level docs at the top of the file and `---` for item docs (symbols, struct fields, enum variants, methods) immediately above the declaration with no blank line. Include short ```` ```abyss ```` examples where helpful. Do not use `----` (4+ dashes) for doc comments.
  - Both `abyssdoc` (`pods/doc`) and `abyssls` hover consume these `--!` / `---` comments directly.
- **Git Commit Discipline**:
  - Single-line English commit messages.
  - Start with an imperative action verb (e.g., `Implement host syscall dispatch in VM`, `Inline embedded lookup into indexer`).
  - High-frequency, atomic commits.
- **Grammar & Editor Sync**:
  - Whenever language grammar or keywords change, also update `docs/`, `.agents/skills/abyss-lang/`, `tools/tree-sitter-abyss`, and `abyss-editors` (`vscode/syntaxes/abyss.tmLanguage.json`, `helix/runtime/queries/abyss/`, `neovim/queries/abyss/`, `zed/languages/abyss/`).
  - Whenever `abyssls` capabilities, configuration options, CLI flags, or watched files change, update `abyss-editors` (`vscode/`, `helix/languages.toml`, `neovim/lua/abyss/init.lua`, `zed/src/lib.rs`, `README.md`) as needed.
  - Whenever Seal syntax, keywords, or builtins change, update `abyss-editors` (`vscode/syntaxes/seal.tmLanguage.json`, `neovim/syntax/seal.vim`, `helix/languages.toml`, `zed/languages/seal/config.toml`).
  - After pushing a new grammar commit to `abysslang/tree-sitter-abyss`, bump the pinned `rev` in `abyss-editors` (`helix/languages.toml`, `zed/extension.toml`).
- **Verification Gates**:
  - Every release must pass `100%` of test suites (all unit, compiler, diagnostic, and pod tests).
  - Multi-round fixed-point bootstrap verification (`./abyss promote 3` or `./abyss release 3`) must produce matching cryptographic hashes across generations.

---

## 3. Standard Release Procedure & Artifacts Catalog

### Automated Release Workflow

Releases are built and published automatically by `.github/workflows/release.yml` whenever a `v*` tag is pushed:

1. **Inspect & Verify Locally**:
   - Review all commits since the previous tag (`git log <PREV_TAG>..HEAD --oneline --stat`) and ensure a clean working tree (`git status --short`).
   - Run the verification gates locally before tagging: `./abyss test-all`, `./abyss sonar-test`, and `./abyss wasm` (verifies freestanding `wasm32-wasi` linking with `-nostdlib`).
   - Choose the next semantic tag (`vX.Y.Z`, bumping minor for architectural/language milestones and patch for targeted fixes).

2. **Push & Trigger GitHub Actions**:
   - Commit any pending changes on `main`, then push `main` and the new tag:
     ```bash
     git push origin main
     git tag vX.Y.Z
     git push origin vX.Y.Z
     ```
   - Wait for the `Release` workflow (triggered on `'v*'`) to finish building Linux/Windows/WASI/bootstrap-C artifacts and running `./abyss release 3`:
     ```bash
     RUN_ID=$(gh run list --workflow=release.yml --limit 1 --json databaseId,headBranch -q '.[] | select(.headBranch=="vX.Y.Z") | .databaseId')
     gh run watch "$RUN_ID" --exit-status
     ```
   - Do not update release notes until the workflow completes with `success`. If CI fails, fix the issue on `main`, re-verify locally, update or bump the tag cleanly, and confirm a green workflow run.

3. **Update GitHub Release Notes**:
   - Read exact published asset sizes/digests via `gh release view vX.Y.Z --json assets` and extract the observed C/ELF fixed-point hashes and test counts from `gh run view "$RUN_ID" --log`.
   - Write the structured release notes following Section 4 (omitting any duplicate `# Abyss vX.Y.Z` heading), then apply and verify with:
     ```bash
     gh release edit vX.Y.Z --notes-file <FILE>
     gh release view vX.Y.Z
     ```

### Artifacts Catalog

Every formal release publishes a deterministic, curated set of artifacts:

| Artifact | Target Platform | Description |
| :--- | :--- | :--- |
| `abyss-linux-x86_64.tar.gz` | Linux (x86_64) | Toolchain archive: `abyssc`, `sonar`, `abyssfmt`, and bundled pods. |
| `abyss-linux-x86_64.tar.gz.sha256` | Linux (x86_64) | SHA-256 checksum for the Linux archive. |
| `abyss-windows-x86_64.zip` | Windows (x86_64) | Toolchain archive: `abyssc.exe`, `sonar.exe`, `abyssfmt.exe`, and bundled pods. |
| `abyss-windows-x86_64.zip.sha256` | Windows (x86_64) | SHA-256 checksum for the Windows archive. |
| `abyssc.wasm` | WebAssembly (WASI) | Standalone WebAssembly compiler with pure compile-time embedded standard library; zero external file dependencies. |
| `abyss-bootstrap-c.tar.gz` | Multi-Platform | Standalone ISO C99 bootstrap sources for Linux, macOS (Darwin), Windows, and WebAssembly with build documentation. |
| `abyss-bootstrap-c.tar.gz.sha256` | Multi-Platform | SHA-256 checksum for the bootstrap bundle. |

*Note: Ephemeral, redundant, or virtual filesystem bundles (such as `vfs_bundle.json`) and individual OS bootstrap files (subsumed by `abyss-bootstrap-c.tar.gz`) are permanently excluded.*

---

## 4. Release Notes Tone & Specification

Use the sizes of the published assets and report only verification that ran. To update an existing GitHub release, wait for the tag workflow to publish its artifacts, then run `gh release edit <VERSION> --notes-file <FILE>`.

When reporting compiler performance, identify the workload, compiler build, target, optimization level, sample count and statistic. Separate compile, process and link times. Detailed profiles use serial optimization and include instrumentation overhead. Report `compiler/` source size independently of imported code, generated output and binary size. For an isolated comparison run both compilers on the same input revision.

### Voice & Tone
- **Minimalist & Structured**: Concise, logical, and cleanly segmented.
- **English Only**: International, objective, technical prose.
- **Zero Fluff**: No hyperbolic marketing language ("revolutionary", "game-changing"). Let the technical merits and benchmarks speak.
- **Precise**: Reference concrete components (`compiler/vm/host.a`, `abyssc.wasm`, fixed-point hashes, test counts).
- **No Duplicate Title Heading**: The GitHub release title already sets `Abyss <VERSION>` (via the release workflow), so begin the release notes directly with the executive summary without repeating `# Abyss <VERSION>`.

### Standard Release Note Template

```markdown
<One to two sentence executive summary stating the primary milestone or theme of the release.>

## Highlights

- **<Key Feature / Architectural Change>**: <Brief description of what was achieved and why it matters.>
- **<Key Feature / Performance Enhancement>**: <Brief description.>

## Changes & Improvements

### Compiler & Architecture
- <Bullet point describing compiler changes, VM improvements, or codegen adjustments.>

### Standard Library & Toolchain
- <Bullet point describing std, pods, or tooling updates.>

## Verification & Stability

- **Test Suite**: ✔ ALL <COUNT> TESTS PASSED (0 failures).
- **Bootstrap Stability**: 3-generation fixed-point bit-identical C hash: `<SHA256_HASH>`.
- **WASM Isolation**: Verified standalone execution without external filesystem access.

## Release Artifacts

| File | Size | Description |
| :--- | :--- | :--- |
| `abyss-linux-x86_64.tar.gz` | `<SIZE>` | Complete Linux x86_64 toolchain and standard library pods |
| `abyss-windows-x86_64.zip` | `<SIZE>` | Complete Windows x86_64 toolchain and standard library pods |
| `abyssc.wasm` | `<SIZE>` | Self-contained WebAssembly compiler with embedded stdlib |
| `abyss-bootstrap-c.tar.gz` | `<SIZE>` | Standalone C99 bootstrap sources for Linux, macOS, Windows, WASI |

## Installation & Quickstart

### Linux x86_64 (Bash)
```bash
curl -fsSL https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.sh | bash
```

### Windows (PowerShell)
```powershell
irm https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.ps1 | iex
```

### Bootstrap from C (Linux, macOS, Windows, WASI)

Extract `abyss-bootstrap-c.tar.gz` and follow its `README.md` for your target. On Linux x86_64:

```bash
tar -xzf abyss-bootstrap-c.tar.gz
cd abyss-bootstrap-c
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O3 -fomit-frame-pointer bootstrap-linux-x86_64.c -o abyssc
./abyssc --version
```
```

---

## 5. Documentation & Book Authoring Standards ("Into the Abyss")

The official book *Into the Abyss* (`docs/`) serves as the definitive, accessible, and code-first guide for programmers learning the language. All chapters must strictly adhere to these pedagogical and structural guidelines:

### 5.1 Voice, Tone & Pedagogy
- **Calm, Gradual, and Step-by-Step**: Introduce one concept at a time. Never dump multiple advanced concepts simultaneously. Build confidence incrementally through code.
- **Code-First Explanation**: Always present a minimal, runnable code example *first*, followed immediately by an explanation of why it works and what executes under the hood.
- **Zero Fluff & High Signal**: No academic verbosity, historical trivia, or marketing hype. Get straight to the syntax and semantics.
- **Mechanical Sympathy**: Explain the hardware and memory consequences of language features (stack vs. heap, cache locality, pointer dereferencing, lack of GC pauses, zero-cost abstractions).
- **International English**: Write clean, modern, accessible technical English.
- **Installed Toolchain Assumption (`abyssc`, `sonar`, `abyssfmt`)**: The book and user-facing tutorials assume the user has installed the official Abyss toolchain via the official installer (`scripts/install.sh` or `scripts/install.ps1`). Tutorials must invoke the installed command-line utilities (`abyssc` for VM runs/builds, `sonar` for project management/testing, and `abyssfmt` for canonical formatting). Never reference internal repository developer scripts like `./abyss` in user-facing book chapters.

### 5.2 Chapter Structure Template
Every book chapter in `docs/` must follow this uniform structure:
1. **Title & Single-Sentence Purpose**: State immediately what capability or problem this chapter covers.
2. **Minimal Working Example**: A bite-sized, runnable Abyss snippet demonstrating the most basic usage.
3. **Incremental Deep-Dives**: 3 to 6 logical sub-sections expanding the concept gradually (e.g., variables -> types -> mutability -> scope).
4. **Under the Hood / Performance Note**: A concise explanation of memory layout, code generation, or zero-cost guarantees.
5. **Idiomatic Patterns vs. Common Pitfalls**: Highlight clean Abyss patterns vs anti-patterns carried over from other languages (e.g. C or Rust).
6. **Bidirectional Navigation**: Every chapter must end with clear markdown links to the previous and next chapters:
   ```markdown
   ---

   [← Previous: <Chapter Name>](<path-to-prev.md>) | [Next: <Chapter Name> →](<path-to-next.md>)
   ```

### 5.3 Code Snippet Invariants in Documentation
- **Strictly Idiomatic Abyss**:
  - Always use `Str` for strings; use `c"..."` only when demonstrating low-level C FFI.
  - Struct definitions must use `name Type` without colons between field names and types.
  - Struct instances must use anonymous literal syntax: `.{ x: 10, y: 20 }`.
  - Rely on the zero-import prelude for `Str`, `Maybe`, `List`, `Map`, `Set`, `String`, `Arena`, `GC`, `alloc`, `print`, `printf`.
  - Respect `print` semantics: `print(x)` appends an automatic newline `\n`. Never write `print("...\n")`.
  - Comments in code examples must use `--` (single-line only). Never use `//`.
  - Omit semicolons everywhere (they cause syntax errors in Abyss).
- **Completeness**: Code examples should be self-contained and runnable or clearly marked if representing an illustrative fragment.

