<p align="center">
  <img src=".github/assets/logo.svg" alt="Abyss" width="360" />
</p>

**Built for the deep. Weightless on the surface.**

Abyss is a self-hosted systems language powered by **Keel**—a unified backend that lowers straight from HIR to AIR and emits native x86-64 ELF, JIT, ISO C99, WASI, and bytecode VM output. Pay zero runtime cost by default, or opt into high-level tooling like a span-based mark-sweep GC whenever a problem calls for it.

- **One backbone, five targets** — Iterate instantly on the AIR interpreter or native JIT; ship x86-64 ELF objects, standalone C99, or isolated `abyssc.wasm`.
- **Zero runtime by default, opt-in GC** — Empty binaries match C byte-for-byte with zero background machinery. When you want managed memory, `GC` and duck-typed allocators (`Arena`, `HeapAlloc`, `FixedBufferAlloc`) plug straight into `List`, `Map`, `Set`, `String(A)`, and `Fmt(A)`.
- **Compile-time first** — First-class types, `cmpt`, layout reflection, macro splices, checked `printf`, and custom display/debug formatting resolve before execution.
- **Deterministic to the bit** — Self-hosting reaches bit-identical multi-generation C and ELF fixed points across a sub-megabyte compiler binary (`abyssc`, `sonar`, `abyssfmt`, `abyssls`).

---

## Two Sides of Abyss

Neither example uses a single `@import`.

### High-level, zero manual cleanup

Opt into the conservative mark-sweep collector from `std/prelude`. Cyclic graphs are collected automatically with no `free` or `destroy` calls:

```zig
gc := cmpt GC.new()

Person :: struct {
    name   Str
    friend &Person
}

meet :: fn() {
    alice := gc.create(Person)
    bob   := gc.create(Person)

    alice.name   = "Alice"
    bob.name     = "Bob"
    alice.friend = bob
    bob.friend   = alice
}

main :: fn() {
    for _ in 100000 {
        meet()
    }
    print("done — collected automatically")
}
```

### Bare-metal, zero runtime

Drop straight down to raw syscalls and executable memory. This x86-64 Linux JIT compiles `"*++*-"` directly into machine code and prints `46`:

```zig
mmap :: extern fn(a &u8, n u64, prot, flags, fd i32, off i64) &u8

compile :: fn(ops Str) &fn(i64) i64 {
    p    := mmap(null(), 4096, 7, 34, -1, 0)                   -- RWX, private anon
    base := p

    *(p as &u32) = 0xf88948, p = p + 3                         -- mov rax, rdi

    for op in ops {
        if op == '*' { *(p as &u32) = 0xe0d148,   p = p + 3 }  -- shl rax, 1
        if op == '+' { *(p as &u32) = 0x02c08348, p = p + 4 }  -- add rax, 2
        if op == '-' { *(p as &u32) = 0x02e88348, p = p + 4 }  -- sub rax, 2
    }

    *p = 0xc3                                                  -- ret
    *(&base as &&fn(i64) i64)
}

main :: fn() {
    print(compile("*++*-")(10))                                -- 46
}
```

---

## Benchmarks

Measured on `x86_64` Linux (`Intel i5-1035G1`, 100K-line equivalent workload, no `ccache`, median of 3–5 runs):

- **Compile time (fastest cold build)**: `0.48s` (`ELF + gcc`) vs `Zig 1.11s`, `Clang -O0 1.12s`, `Go 1.94s`, `Rust 3.66s`
- **Binary size (smallest stripped)**: `507 KB` (`C99 → GCC -Os -s`) matching `C/C++ 507 KB`, vs `Zig 608 KB`, `Rust 967 KB`, `Go 2.97 MB`
- **Compiler size (core binary)**: `0.9 MB` (`abyssc`) vs `GCC 44 MB`, `Go 53 MB`, `Zig 173 MB`, `Rust 355 MB`
- **Runtime speed (peak optimized)**: `405 ms` (`C99 → Clang -O3`) alongside `Rust 390 ms`, `Zig 399 ms`, `C/C++ 407 ms`, vs `Go 2.40 s`

---

## Installation

```sh
# Linux (x86_64)
curl -fsSL https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.sh | bash

# Windows (x86_64 PowerShell)
irm https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.ps1 | iex
```

---

## Website

Visit the official website at [jhosein58.github.io/abyss](https://jhosein58.github.io/abyss), or read the [Into the Abyss](docs/README.md) book directly in this repository.

---

## License

[MIT](LICENSE)
