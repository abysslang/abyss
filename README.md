<p align="center">
  <img src=".github/assets/logo.svg" alt="Abyss" width="360" />
</p>

**Built for the deep. Weightless on the surface.**

Abyss is a self-hosted systems language with zero runtime by default, opt-in garbage collection, and native x86-64, C99, and WebAssembly output.

---

## Two Sides of Abyss

Both examples use the prelude.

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

## Typed reflection

A field loop specializes its body for each visible field of a struct or tuple. The name and type are constants, so the same function can read fields of different types.

```abyss
show :: fn(value T: type) {
    for cmpt .(name, ty) in T {
        item: ty = value[name]
        printf("{} {} = {}\n", .(name, info(ty).name, item))
    }
}

main :: fn() {
    show(.{ count: 7 as u32, ready: true })
}
```

See [compiler services and syntax](docs/04-reference/07-compiler-services.md) for type queries, module loading and source locations.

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

[Seal](docs/04-reference/09-seal.md) checks contracts against linked Linux x86-64 executables. Use [Sonar Seal](docs/04-reference/08-pods-and-testing.md#verifying-a-pod-with-seal) to discover contracts from dependencies, issue a lock for a direct-call closure and replay its certificate. Ordinary builds and tests do not require proof files.

Seal is experimental. The HOL kernel checks conditional circuit equations, local Boolean rules and numerical induction. The [trust boundary](pods/seal/README.md#trust-boundary) still includes machine translation, memory modeling and generation of verification conditions. A successful replay covers the selected contracts under the recorded assumptions.

---

## Dive Deeper

Visit the official website at [abysslang.github.io](https://abysslang.github.io), or read the [Into the Abyss](docs/README.md) book directly in this repository.

---

## License

[MIT](LICENSE)
