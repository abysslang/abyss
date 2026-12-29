# Pods & Testing

A **pod** is an Abyss package: a directory with a `pod.json` manifest and one or more `.a` files. The `sonar` tool resolves, vendors, builds, and tests pods. Alongside `core` and `std`, the toolchain ships pods including `cli`, `test`, `json`, and `simd`.

```sh
sonar init my-app
cd my-app
sonar run
```

---

## 1. The `pod.json` Manifest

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

| Field | Meaning |
| :--- | :--- |
| `name` | Pod name; the key other pods use in `dependencies`. |
| `version` | Semantic version. |
| `entry` | Source file built by default. |
| `dependencies` | Map of dependency name to `version`/`git`/`subdir`, or `path`. |
| `c_build` | Native sources, include dirs, C flags, and linker flags. |

`name`, `version`, and `entry` have defaults (`unnamed`, `0.1.0`, `main.a`), so a minimal manifest can list only `dependencies`. A dependency may also be written as a bare version string, `"json": "^0.1.0"`. `sonar init` writes a manifest with an empty `dependencies` object and an empty `c_build` block.

A dependency may be remote or local:

```json
{
  "dependencies": {
    "json": {
      "version": "^0.1.0",
      "git": "https://github.com/jhosein58/abyss.git",
      "subdir": "pods/json"
    },
    "math": {
      "version": "^1.2.0",
      "path": "../math"
    }
  }
}
```

## 2. Sonar Commands

| Command | Effect |
| :--- | :--- |
| `sonar init [name]` | Write a starter `pod.json`. |
| `sonar add <pod> [ver]` | Add a dependency from the central index and vendor it. |
| `sonar update` | Refresh the local package index. |
| `sonar vendor` | Resolve dependencies and vendor them into `.abyss/sonar/vendor/`. |
| `sonar build [src] [out]` | Compile the pod (and native sources) into a binary. |
| `sonar run [src] [-- args...]` | Run a pod and forward arguments to it. |
| `sonar test [target]` | Discover and run unit suites under `tests/`. |
| `sonar seal prove` | Link a Linux x86-64 ELF, verify the selected contracts and publish a package lock. |
| `sonar seal check` | Relink, validate the lock and replay the cached certificate. |
| `sonar seal status` | Relink and report artifact freshness without proof checking. |

Pass `-O0` through `-O3` to `build`, `run`, or `test` to select the compiler's optimization level. With C99, the same level applies to the generated C. `--backend` accepts `c99` (the default) or `elf` for all three commands. `run` and `test` also accept `vm` and `jit` for direct execution. ELF and JIT require a Linux x86-64 host; VM and JIT cannot link native C dependencies.

Resolution walks the dependency graph, keeps one entry per pod name, and prefers the highest version seen as long as every requirement is satisfied. A requirement that cannot be satisfied is reported as a version mismatch, and two different majors for the same pod are rejected instead of silently unified. A dependency cycle is detected during traversal and resolved once, so mutual dependencies do not loop.

Git dependencies with the same URL share one shallow cache in `.abyss/sonar/cache/git/`. Sonar checks out only the requested pod directories, including sibling pods required by relative path dependencies. Pods that wrap C libraries declare their sources and flags under `c_build`; generated C and object files use a temporary directory under `.abyss/sonar/tmp/`.

### Verifying a pod with Seal

Seal is optional. Ordinary builds and tests do not invoke the verifier.

A fresh pod can run `sonar seal prove --json` followed by `sonar seal check --json` without authoring a specification. Set `"seal"` in `pod.json` to `"contracts"`, `"memory"`, `"heap"`, `"dynamic"`, `"gc"`, `"process"` or `"conservative"`. Pin that choice in CI. A named `--entry` otherwise defaults to contracts. With no selection Sonar follows a unique closed lock, uses contracts when `seal/specs` or `seal/seal.lock` exists, and defaults to `memory` for a fresh pod. Conflicting selections fail. A declared `heap` policy also takes precedence over `--memory`.

`--memory` checks stack and static storage. `--heap` adds a fixed explicit-root pool. `--dynamic` supports successful libc heap operations and arena generations. `--gc` additionally requires a populated explicit-root collection on every path. `--process` checks managed allocation through hosted return. `--conservative` requires a populated collection using the linked register, stack and global scanner. Inspect `requires_root_exclusions` and [the precise assumptions](09-seal.md#native-conservative-capture). See [Ledger](../../pods/seal/examples/ledger/) for an ordinary `GC.new()` application. These four dynamic profiles can combine their checks with an optional `seal/uses` file containing whitespace-separated contract names. Each name must be visited in the executable and resolve to a single provider. Libraries ship contracts and optional tactics. Sonar supplies the linked program and the search directories for dependencies and `std`.

See [Canopy](../../pods/seal/examples/canopy/) for a pod with `"seal":"gc"`. Its [selection](../../pods/seal/examples/canopy/seal/uses) is part of the proof policy. Archive `seal/gc.lock` and the matching evidence under `.abyss/seal-cache`. Keep a separate copy of the exact ELF when publishing a release. Review all `contracts` entries, including `assumed` runtime dependencies.

For a [closed executable](09-seal.md#check-a-closed-executable), require exit zero and check `profile`, `mode`, `ok`, `replayed` and `end_to_end` against an independently controlled policy. Closed `status` replays the evidence but leaves `end_to_end` false. Contract `status` only checks freshness.

For a function contract, start with a pod using the contracts profile. On Linux x86-64 put the following in a pod's `main.a`.

```abyss
mem :: import("std").mem

clear :: extern fn(d &u8, n u64) { mem.mem_zero(d, n) }

main :: fn() {
    bytes: [8]u8
    clear(&bytes[0], 8)
}
```

Write `seal/specs/clear.spec.seal` in the same pod.

```text
fn clear(d:ptr,n:u64)
region(d,n)
modifies(d,0,n)
ensures fill(d,0,n)
```

Run these commands from the directory containing `pod.json`.

```sh
sonar seal prove --entry clear --json
sonar seal status --entry clear --json
sonar seal check --entry clear --json
```

The default optimization level is `-O2`. Use the same entry and level (`-O0` through `-O3`) for every step. In the contracts profile, omitting `--entry` selects all local contracts as roots. Sonar builds a non-PIE ELF in `.abyss/seal-cache/` and supplies Seal with the resolved dependency directories and the installed `std`. You can set `ABYSS_SEAL` to an absolute path to the checker. `mem_zero` and `mem_set` come from [the standard library](../../pods/std/seal/specs/). The verifier follows the calls retained by this exact link. It checks inlined code in its caller.

Ship one matching `fn` per `seal/specs/NAME.spec.seal` and optionally `seal/proofs/NAME.seal`. The lock at `seal/seal.lock` describes one selection. Its rows include provider, digests, direct callees and assumptions. Keep the aggregate `.vc` with the build artifacts for replay on another machine. Missing evidence, different ELF bytes, changed proof text or a modified lock cause `check` to fail. The JSON report gives `resolved_spec_path`, `resolved_proof_path`, `stale_callees` on stale rows, and counterexamples for failed verification conditions. Repair a failing leaf and run `prove` again after reviewing the intended changes.

Only `check` with exit code zero, `ok` and `replayed` confirms replay. `status` can confirm matching hashes for untrusted contents. Pin the checker, selected roots, original requirements and allowed runtime assumptions independently. For a separately built release image use [standalone bundle verification](../../pods/seal/README.md#package-verification). A check of this example covers `clear` and its linked dependencies. The rest of `main` is outside that claim.

## 3. The `test` Pod

`import("test")` provides assertions, a per-test context, and a suite runner.

### Fatal Assertions

The standalone assertions halt the program on failure, printing a colored diff and then falling with the current source location:

| Function | Signature |
| :--- | :--- |
| `assert` | `fn(cond bool, hint Str)` |
| `assert_true` / `assert_false` | `fn(cond bool, hint Str)` |
| `assert_eq` / `assert_ne` | `fn(T type, actual T, expected T, hint Str)` |
| `assert_gt` / `assert_ge` / `assert_lt` / `assert_le` | `fn(T type, actual T, expected T, hint Str)` |
| `assert_str_eq` / `assert_str_ne` | `fn(actual Str, expected Str, hint Str)` |
| `assert_null` / `assert_not_null` | `fn(T type, ptr &T, hint Str)` |

The type argument comes first, so the generic `T` is known even when the values could be ambiguous.

### The `Test` Context

A `Test` collects failures instead of stopping, so one test case can run every assertion:

| Member | Signature |
| :--- | :--- |
| `assert` | `fn(self &Self, cond bool, hint Str)` |
| `assert_true` / `assert_false` | `fn(self &Self, cond bool, hint Str)` |
| `assert_eq` / `assert_ne` | `fn(self &Self, T type, actual T, expected T, hint Str)` |
| `assert_gt` / `assert_ge` / `assert_lt` / `assert_le` | `fn(self &Self, T type, actual T, expected T, hint Str)` |
| `assert_str_eq` / `assert_str_ne` | `fn(self &Self, actual Str, expected Str, hint Str)` |
| `assert_null` / `assert_not_null` | `fn(self &Self, T type, ptr &T, hint Str)` |
| `fail` | `fn(self &Self, msg Str)` |

Each case receives a `&Test` from the suite. A `TestFunc` is `fn(t &Test)`.

### The `Suite` Runner

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(arena &Arena, name Str) Self` | Create a suite. |
| `add` | `fn(self &Self, name Str, func TestFunc)` | Register a case. |
| `run` | `fn(self &Self) bool` | Run all cases; `true` if all passed. |
| `run_and_exit` | `fn(self &Self)` | Run and fall if any case failed. |

```abyss
Arena :: import("std").allocator.Arena
Suite :: import("test").Suite
Test :: import("test").Test

test_math :: fn(t &Test) {
    t.assert_eq(i32, 2 + 2, 4, "addition")
    t.assert_true(10 > 5, "ordering")
}

test_strings :: fn(t &Test) {
    t.assert_str_eq("abyss", "abyss", "equality")
}

main :: fn() {
    arena := Arena.new(4096)
    suite := Suite.new(&arena, "Example")
    suite.add("math", test_math)
    suite.add("strings", test_strings)
    suite.run_and_exit()
    arena.destroy()
}
```

`Color` in the `test` pod exposes the ANSI helpers used by the reporters.

## 4. The `cli` Pod

Declare options once to parse into a struct and generate help. Each field name is checked at compile time against the type selected by its declaration.

```abyss
cli :: import("cli")
Arena :: import("std").allocator.Arena
io :: import("std").io
sys :: import("std").sys

Settings :: struct { verbose bool, count u64 }
Parser :: cli.Parser(Settings)
Option :: cli.Option(Settings)

main :: fn() i32 {
    arena := Arena.new(4096)
    options: [2]Option = .[
        cli.flag(Settings, "verbose", "--verbose", "Show details").with_alias("-v")
        cli.value(Settings, u64, "count", "-n", "N", "Number of items", cli.unsigned)
    ]
    app := Parser.new(
        "demo"
        "Process some items"
        ""
        Slice(cli.Command).empty()
        Slice(Option).new(&options[0], 2)
    )
    settings: Settings = .{ verbose: false, count: 1 }
    result := app.parse(cli.process_args(), 0, &settings)
    status := match result.status {
        cli.Status.ok { print(settings.count), 0 }
        cli.Status.help { io.write(app.terminal_help(&arena, result.command)), 0 }
        else { sys.write_stderr(result.message(&arena)), sys.write_stderr("\n"), 1 }
    }
    arena.destroy()
    status
}
```

- `flag` sets a `bool`. `value` uses a reader of type `&fn(Str) Maybe(T)`, `optional` stores a successful read in a `Maybe(T)`, and `repeated` appends to a caller-owned `Vec(T)`. Initialize fields with your defaults before parsing. Use `.with_default("text")` on a value option to allow the bare spelling; explicit overrides use `--name=value`.
- `arg` stores a positional value in a `cli.Token`, which retains its original argument index. Use `.require()` for a required positional. Name commands with `cli.Command.new`; scope an option with `.in_command(id)`. Use nonzero command IDs. An unscoped option is global; a scoped option uses the command selected at that point in parsing.
- `--` ends option parsing. Commands using `.forwarding()` record the separator index in `Result.tail` after at least one positional. Use `.forwarding_after_separator()` to forward only arguments after `--`, even when the caller uses a default positional value. Forward the remaining arguments unchanged.
- The parser borrows the argument strings and schema slices. Keep them alive while using the parsed strings or generating help. Parsing mutates the supplied settings as it goes, so discard them on an error. The caller decides how to print help, version text, and diagnostics and which status to exit with.
- Use `terminal_help` when writing help to standard output. It adds color on supported terminals and respects `NO_COLOR` and `TERM=dumb`. Use `help` for plain text regardless of the destination.
- Use `.in_overview()` on a command option to list it in root help without making it valid outside that command. Use `find_command(name)` to look up a command by name or alias when adding a help subcommand.

## 4. The `json` Pod

`import("json")` is a zero-dependency JSON parser.

```abyss
Arena :: import("std").allocator.Arena
parse_json :: import("json").parse_json
JsonKind :: import("json").JsonKind

main :: fn() {
    arena := Arena.new(4096)
    document := parse_json(&arena, "{\"name\": \"abyss\", \"version\": 1}")
    if document.is_some() {
        value := document.unwrap()
        if value.kind == JsonKind.obj_val {
            print(value.get_str("name").unwrap_or("?"))
        }
    }
    arena.destroy()
}
```

`JsonKind` is `enum u8 { null_val, bool_val, num_val, str_val, arr_val, obj_val }`.

`JsonVal` holds `kind`, `str_val`, `bool_val`, `int_val`, `keys`, and `vals`. Build values with `null`, `from_bool`, `from_num`, `from_str`, `from_arr`, and `from_obj`, and read them with:

| Member | Result |
| :--- | :--- |
| `get(key)` | `Maybe(JsonVal)` |
| `get_str(key)` | `Maybe(Str)` |
| `get_obj(key)` | `Maybe(JsonVal)` |
| `get_arr(key)` | `Maybe(Vec(JsonVal))` |

`JsonParser` exposes `new(arena, src)`, `peek`, `bump`, `skip_ws`, and the `parse_*` steps for streaming; `parse_json(arena, src)` parses a whole document.

## 5. The `simd` Pod

`import("simd")` provides fixed-width vectors and lane operations. `Simd(T, N)` is a generic vector with `N` compile-time lanes. To use native vector instructions, emit C with `abyssc b` and link with `-lm`:

```abyss
simd :: import("simd")

main :: fn() {
    a := simd.f32x4.splat(1.5)
    b := simd.f32x4.splat(2.0)
    c := a.fma(b, simd.f32x4.splat(0.5))
    print(c.sum())

    mask := a.cmp_lt(b)
    print(simd.f32x4.select(mask, a, b).get(0))
}
```

| Group | Members |
| :--- | :--- |
| Construction | `splat`, `zero`, `from_array`, `load`, `store` |
| Lanes | `get`, `set`, `extract`, `insert`, `reverse` |
| Arithmetic | `add`, `sub`, `mul`, `div`, `neg`, `abs`, `min`, `max`, `clamp`, `fma` |
| Bitwise (integer) | `bit_and`/`and_`, `bit_or`/`or_`, `bit_xor`/`xor_`, `bit_not`/`not_` |
| Reductions | `sum`, `product`, `reduce_min`, `reduce_max`, `dot` |
| Comparison | `cmp_eq`/`cmpeq`, `cmp_ne`/`cmpne`, `cmp_lt`/`cmplt`, `cmp_le`/`cmple`, `cmp_gt`/`cmpgt`, `cmp_ge`/`cmpge` |
| Selection | `select(mask, on_true, on_false)` |
| Transcendentals | `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `exp`, `exp2`, `ln`, `log2`, `log10`, `sqrt`, plus `*_fast` approximations |

`SimdMask(N)` supports `all()`, `any()`, `none()`, `count_ones()`, `get(idx)`, and `set(idx, val)`. Type aliases include `f32x4`, `f32x8`, `f64x2`, `f64x4`, `i32x4`, `i32x8`, `u32x4`, `u32x8`, `i64x2`, `i64x4`, `i16x8`, `i8x16`, and their unsigned variants, plus the mask aliases `m2`, `m4`, `m8`, and `m16`.

`abyss_simd_cpu_features()` reports the baseline and portable feature bits for the target.

---

[Previous: Compiler Services and Syntax](07-compiler-services.md) | [Next: Proving with Seal →](09-seal.md)
