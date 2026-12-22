<p align="center">
  <img src=".github/assets/logo.svg" alt="Abyss" width="360" />
</p>

**Built for the deep. Weightless on the surface.**

Abyss is a self-hosted systems language with zero runtime by default, opt-in garbage collection, and native x86-64, C99, and WebAssembly output.

---

## Two Sides of Abyss

Neither example uses a single `@import`.

### High-level, zero manual cleanup

Opt into the mark-sweep collector implemented entirely in `std`—the compiler itself knows nothing about it. Cyclic graphs are collected automatically with no `free` or `destroy` calls:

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

Drop straight down to raw syscalls and executable memory. This x86-64 Linux JIT compiles `"*++*-"` directly into machine code and prints `43`:

```zig
mmap :: extern fn(a &u8, n u64, prot, flags, fd i32, off i64) &u32

compile :: fn(ops Str) &fn(i64) i64 {
    p    := mmap(null(), 4096, 7, 0x22, -1, 0) -- RWX, private anon
    base := p

    *p = 0x90f88948, p += 1                    -- mov rax, rdi; nop

    for op in ops {
        *p = match op {
            '*'  { 0x01e0c148 }                -- shl rax, 1
            '+'  { 0x01c08348 }                -- add rax, 1
            '-'  { 0x01e88348 }                -- sub rax, 1
            else cont
        }
        p += 1
    }

    *p = 0xc3                                  -- ret
    *(&base as &&fn(i64) i64)
}

main :: fn() {
    print(compile("*++*-")(10))                -- 43
}
```

---

## Installation

```sh
# Linux (x86_64)
curl -fsSL https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.sh | bash

# Windows (x86_64 PowerShell)
irm https://raw.githubusercontent.com/abysslang/abyss/main/scripts/install.ps1 | iex
```

---

## Seal

[Seal](docs/04-reference/09-seal.md) is an early-stage binary verifier in active development—not ready for production yet.

**Vision:** a tight feedback harness for agentic development—prove programs end-to-end directly from the linked binary using a tiny HOL kernel, with zero source changes and no trust in the compiler.

---

## Dive Deeper

Visit the official website at [jhosein58.github.io/abyss](https://jhosein58.github.io/abyss), or read the [Into the Abyss](docs/README.md) book directly in this repository.

---

## License

[MIT](LICENSE)
