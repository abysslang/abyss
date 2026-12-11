# Tooling & Workflow

The Abyss toolchain includes three programs:

1. **`abyssc`** — the compiler. It interprets AIR, runs native code through its JIT, or emits C99 and ELF objects.
2. **`sonar`** — the package manager and build driver for pods.
3. **`abyssfmt`** — the canonical source formatter.

---

## 1. Installation

### Linux (x86_64)

```sh
curl -fsSL https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.sh | bash
```

The installer downloads the latest release archive, extracts the tools into `~/.abyss/bin`, and adds that directory to your shell's `PATH`. Set `ABYSS_INSTALL_DIR` to install elsewhere and `ABYSS_VERSION` to pin a release. The script currently checks for Linux `x86_64`; on other hosts build the toolchain from source (see [Architecture](../01-overview/architecture.md)).

### Windows (PowerShell)

```powershell
irm https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.ps1 | iex
```

### From a local checkout

On Linux, run these commands from the repository root:

```sh
./abyss install
export PATH="$HOME/.abyss/bin:$PATH"
```

This builds `abyssc`, `sonar`, and `abyssfmt` from your current checkout, including local changes, with `-O3` in both Abyss and GCC. It installs them with their bundled pods. Use `ABYSS_INSTALL_DIR=/path/to/prefix ./abyss install` to keep a separate installation. Put that prefix’s `bin` directory on your `PATH` and export `ABYSS_INSTALL_DIR` so the tools can find its bundled pods.

### Verifying the installation

Open a new terminal session and check that the tools respond:

```sh
abyssc --version
abyssc --help
sonar help
abyssfmt --help
```

## 2. Run Source Directly

During development, run source directly:

```sh
abyssc r main.a
```

On Linux x86-64, use `--jit` to run native code in the same process:

```sh
abyssc r --jit main.a
abyssc r --jit -O2 --profile main.a -- --guest-option
abyssc r --interp main.a
```

Both modes parse, type-check, and lower to AIR. Interpretation is the default and also handles `cmpt` blocks and `#` splices during type checking. Both run modes default to `-O0`; use `-O1` through `-O3` to trade compilation time for optimization. Put compiler flags before the source and use `--` to pass flags to the program. The source path becomes the guest's argument zero. Features such as native threads and C header expressions require native execution or a build.

Use `abyssc run --help` or `abyssc build --help` for command usage. Long options that take values accept both `--target linux` and `--target=linux`. Repeat `-I` or `--map` to add multiple import search paths or mappings. Unknown options and missing or invalid values are reported before compilation.

The JIT needs no C compiler, assembler, or linker on the host. It can call symbols from the host C runtime and reports a missing symbol before running the program. It shares the ELF backend's System V ABI and its supported C header layouts and constants. Some wide arithmetic operations use compiler runtime helpers. For other platforms, cross-compiling, or arbitrary C headers and libraries, use a C99 build.

## 3. The Native Loop: Emit C99

```sh
# emit a translation unit
abyssc b main.a out.c

# build it with your system C compiler
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O3 out.c -o my_program
./my_program
```

If you omit the output path, `abyssc` writes `out.c`. Use `--library` to emit a library-shaped translation unit instead of an executable entry point.

On Linux, pass `--incremental` to reuse compiler work across builds:

```sh
abyssc b --incremental main.a out.c
abyssc b --incremental --emit-obj --hosted main.a out.o
```

The compiler keeps disposable data in `.abyss/cache` under the working directory. It can reuse the full C99 or ELF output if the compiler, settings, source, and resolved inputs are unchanged. After an edit, it reuses tokens and eligible function-local AIR optimizations. Builds that execute compile-time AIR still re-run the frontend, since it can observe external state. The flag affects compiler output; linking and downstream C compilation still run separately. Builds without the flag do not use the disk cache.

### Cross-compilation

`--target` and `--arch` select the output platform, and the flags may appear anywhere on the command line:

```sh
# WASI
abyssc b --target wasi --arch wasm32 main.a program.c
clang --target=wasm32-wasi -ffreestanding -nostdlib program.c -o program.wasm

# Windows from Linux
abyssc b --target windows --arch x86_64 main.a program.c
x86_64-w64-mingw32-gcc -O3 program.c -o program.exe

# Freestanding
abyssc b --target freestanding --arch x86_64 main.a program.c
```

Supported targets are `linux`, `windows`, `darwin`, `wasi`, and `freestanding`; supported architectures are `x86_64`, `aarch64`, and `wasm32`.

### Module search paths

- `-I <dir>` (or `-I<dir>`) adds a directory to the module search path.
- `--map <prefix>=<path>` rewrites module names before resolution, which is how pods are mounted: `--map json=/abs/path/to/pods/json`.

Both are described in [Modules & Imports](../03-the-guide/08-modules-and-imports.md).

## 4. Packages and Builds with `sonar`

A package is called a **pod** and is described by a `pod.json` manifest.

### Creating a pod

```sh
sonar init my-app
cd my-app
```

This writes a manifest:

```json
{
  "name": "my-app",
  "version": "0.1.0",
  "entry": "main.a",
  "dependencies": {},
  "c_build": {
    "sources": [],
    "include_dirs": [],
    "c_flags": [],
    "ld_flags": []
  }
}
```

`entry` names the source file built by default. A dependency may use `path` for a local pod or `version` and `git` (plus an optional `subdir`) for a remote one. `c_build` describes native sources and linker flags for pods that wrap C libraries.

### Building and running

```sh
sonar build
sonar run --backend vm -O0
sonar run --backend jit -O2 -- "an argument"
```

`sonar build` and `sonar run` use C99 by default. Use `--backend elf` to generate an ELF object and link it into an executable on Linux x86-64. Both build backends report the elapsed time and binary path on stderr. Sonar colors its status messages on supported terminals and honors `NO_COLOR`. Run `sonar help` for an overview or `sonar help run` for the options specific to `run`.

`sonar run --backend vm` interprets AIR, and `sonar run --backend jit` executes generated machine code on Linux x86-64. These modes do not produce a binary or link native C dependencies. Pass program arguments after `--`, even when using the entry file from the manifest. Sonar preserves the program's stdout and exit status.

By default, Sonar writes the binary to `.abyss/sonar/bin/<pod>` and keeps its dependencies and build files under `.abyss/sonar/`. Use `sonar build SOURCE OUTPUT` to choose a different binary path, and `sonar build --help` for available arguments. Add `.abyss/` to your project's ignore file.

### Dependencies

```sh
sonar add json        # add a pod from the central index
sonar update          # refresh the local index
sonar vendor          # vendor dependencies into .abyss/sonar/vendor/
```

Resolution keeps one entry per pod and prefers the highest version seen while every requirement stays satisfied; an unsatisfiable requirement is a version mismatch, and conflicting majors are rejected instead of silently unified. Dependency cycles are detected during traversal and resolved once.

### Tests

```sh
sonar test            # discover and run the pod's test suites
sonar test <target>   # run a specific test target
```

## 5. Formatting with `abyssfmt`

Formatting is canonical, so there is nothing to debate:

```sh
abyssfmt main.a
abyssfmt src/
abyssfmt --width 80 src/
```

The formatter indents with four spaces, separates statements with newlines, and lays out multiline struct and array literals vertically. The default line width is `100`; `--width N` accepts `1`–`1000`. Comments are single-line and start with `--`; the formatter keeps them attached to the line they document. `abyssfmt --help` prints usage.

Run the formatter before committing. A file that is already formatted is left unchanged, so a second run with no diff is a good check.

## 6. Editor Completion

Open the project folder in VS Code with the Abyss Language Server extension enabled. In a trusted workspace, type `.` after a value, type, or module to see its available members. Use **Ctrl+Space** inside a function to list the bindings in scope.

Start typing a name to search unopened project files. Accepting a suggestion labelled with its module path inserts the import at the top of the file. Choose the package suggestion to import a namespace such as `std`, or choose a binding to import it directly. Prelude bindings such as `print` are available without an import; if your project defines other bindings with that name, their module paths distinguish them.

---

[Previous: Whirlwind Tour](whirlwind-tour.md) | [Next: Basics →](../03-the-guide/01-basics.md)
