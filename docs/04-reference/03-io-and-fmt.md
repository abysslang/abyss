# I/O & Formatting

Use `std/io` to read input and write to the console. Use `std/fmt` to build strings with templates checked at compile time.

```abyss
write :: @import("std").io.write

main :: fn() {
    print("Welcome to Abyss")
    write("[")
    write("OK")
    print("]")
    printf("position: ({}, {})\n", .(10, 20))
}
```

---

## 1. Console Output

| Function | Source | Newline | Notes |
| :--- | :--- | :--- | :--- |
| `print(value)` | `std/io`, prelude | Yes | Formats `value` and appends `\n`. |
| `write(value)` | `std/io` | No | Formats `value` with no newline. |
| `printf(pattern, args)` | `std/io`, prelude | No | Compile-time `pattern` and a tuple of arguments. |

`print` behaves like `println` elsewhere. Do not add `\n` to its argument:

```abyss
print("done")          -- prints "done" plus one newline
```

`write` is the inline form, and `printf` writes a formatted template:

```abyss
write :: @import("std").io.write

main :: fn() {
    write("loading")
    write(".")
    write(".")
    print(" done")

    x := 100
    y := 200
    printf("x={}, y={}\n", .(x, y))
}
```

`print` and `write` accept any value: integers, floats, `bool`, `Str`, enums, structs, unions, and arrays. A `Str` prints as its bytes at the top level; nested strings inside a struct are quoted.

### Low-Level Writers

`std/io` also exposes the primitives the high-level functions are built on:

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `write_str` | `fn(value Str)` | Write raw bytes to standard output. |
| `write_byte` | `fn(value u8)` | Write one byte. |
| `print_codepoint` | `fn(cp u32)` | UTF-8 encode one code point and write it. |

## 2. Standard Input

```abyss
io :: @import("std").io
Arena :: @import("std").allocator.Arena

main :: fn() {
    arena := Arena.new(1024)
    input := io.stdin()
    io.write("Age: ")
    age := input.read(u8, &arena)
    if @is(age, u8) {
        printf("Next year: {}\n", .((age as u8) as u32 + 1))
    } else {
        print((age as io.InputError).message())
    }
    arena.destroy()
}
```

Keep one reader per stream: it buffers bytes beyond the current read. Use `io.stdin()` for terminal or redirected input and `io.Reader.from_handle(file.handle)` for an open `std/fs` file. The reader borrows the handle; close files yourself after reading. Use the reader for all reads from that handle while it is active.

| Operation | Result |
| :--- | :--- |
| `input.read_line(&arena)` | One line, with LF or CRLF removed. An empty line and a final line without a newline are both valid. |
| `input.read_token(&arena)` | One token separated by ASCII whitespace. It skips leading whitespace and leaves the trailing separator for the next operation. |
| `input.read(T, &arena)` | Read one token and parse it as `T`. A rejected token is consumed. |
| `input.read_byte()` | One raw byte. |
| `input.read_bytes(dst)` | Copy into a `Slice(u8)` and return the number written. A read may be short; a zero-length slice succeeds without touching the stream. |
| `io.parse(T, text)` | Parse a complete `Str` without reading from a stream. |

The result is a tagged union `value_type | io.InputError`. Check `@is(result, value_type)` or `@is(result, io.InputError)` (or `match`) before casting with `as`. `end_of_input` means no further item is available; `read_failed` signals a stream error. `invalid` and `out_of_range` distinguish bad text from a value that cannot fit its target type.

For repeated reads, create one `String.new(&arena)` and pass it to `read_line_into(&buf)`, `read_token_into(&buf)`, or `read_into(T, &buf)`. Each read replaces its contents while retaining its capacity. A returned `Str` borrows the buffer and is valid until it is reused. The methods taking an arena directly return text valid until that arena is reset or destroyed.

`io.parse` accepts `Str` unchanged, `bool` as lowercase `true` or `false`, and fixed-width signed and unsigned integers through 128 bits. Integers support decimal and `0x`, `0o`, or `0b` prefixes, with underscores between digits. Scalar parsing ignores outer ASCII whitespace. Hosted `f32` and `f64` parsing accepts finite decimal numbers, including exponents, and expects the default C numeric locale for the decimal point. It rejects overflow and nonzero values that round to zero. On WASI and freestanding targets, float parsing reports `unsupported`.

Line and token reads preserve input bytes without validating UTF-8.

## 3. Format Templates

A format template is a compile-time `Str`. The formatter checks the template against the argument tuple before generating code.

- Each `{}` or `{:?}` consumes the next tuple element. Write `{{` and `}}` for literal braces.
- `{}` uses the same display rules as `print`, `write`, `String(A).of` and `Fmt(A).value`.
- `{:?}` shows the structure of the value. It skips custom display methods throughout the value, quotes `Str` and prints pointer addresses, including `&u8` buffers.
- Too few or too many arguments, an unclosed `{`, an unmatched `}`, or a non-tuple argument list is a compile error.
- The pattern must be a compile-time `Str`; a runtime pattern is rejected.

```abyss
fmt :: @import("std").fmt.fmt
Arena :: @import("std").allocator.Arena

main :: fn() {
    arena := Arena.new(64)
    print(fmt(&arena, "hello {}", .("Abyss")).as_str())
    arena.destroy()
}
```

### Custom display

```abyss
Point :: struct {
    x i32
    y i32

    display :: fn(self &Self, F type, f &F) {
        f.write("({}, {})", .(self.x, self.y))
    }
}

main :: fn() {
    arena := Arena.new(512)
    points := AList(Point).new(&arena)
    points.push(.{ x: 2, y: 3 })
    print(points)
    printf("{:?}\n", .(points.get(0)))
    arena.destroy()
}
```

`print(points)` writes `[(2, 3)]`. The `{:?}` placeholder shows the fields of `Point`. A struct or enum can define `display` with the signature above. The formatter checks for the method at compile time and generates a direct call. Values without a method use the existing reflection rules. Pass the value itself to select its display method. Printing a pointer does not select the method of its target.

The formatter borrows the destination for the duration of the call. Use `f.str(s)` for literal bytes, `f.char(c)` for one byte, `f.write(pattern, args)` for a template and `f.value(item)` for a nested value. Use `f.text(s)` for string-like values that need quoting when nested. Write directly to the formatter and leave the final newline to the caller.

Lists, vectors and slices print their elements in order. A worklist shows only the remaining items. Maps and sets visit occupied slots in table order, which can change after a resize. Formatting elements reuses the destination buffer. Growing the buffer can still allocate memory.

## 4. Building Strings with `std/fmt`

`fmt` allocates a fresh `String`; `fmt_into` appends to an existing buffer without an intermediate allocation:

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `fmt` | `fn(alloc &A: type, cmpt pattern Str, args T: type) String(A)` | New buffer in `alloc`. |
| `fmt_into` | `fn(out &String(A: type), cmpt pattern Str, args T: type)` | Append into `out`. |

```abyss
fmt :: @import("std").fmt.fmt
fmt_into :: @import("std").fmt.fmt_into
Arena :: @import("std").allocator.Arena
write :: @import("std").io.write

main :: fn() {
    arena := Arena.new(4096)
    report := fmt(&arena, "header: {}\n", .("start"))
    fmt_into(&report, "body: {}\n", .("data"))
    fmt_into(&report, "footer: {}\n", .("end"))
    write(report.as_str())
    arena.destroy()
}
```

### `Fmt`, the Chaining Builder

`Fmt` assembles a fragment from runtime pieces with a fluent API, which is handy when the shape depends on the values:

```abyss
fmt :: @import("std").fmt
Arena :: @import("std").allocator.Arena

main :: fn() {
    arena := Arena.new(256)
    text := fmt.Fmt(Arena).new(&arena).str("point(").value(3).comma().value(4).str(")").as_str()
    print(text)
    arena.destroy()
}
```

The builder exposes `value`, `str`, `cstr`, `char`, `uint32`, `uint64`, `int32`, `boolean`, `space`, `newline`, `semi`, `comma`, `paren`, `wrap`, `sym`, `binary`, `indent`, `as_str`, and `print`.

## 5. `String`

`std/string.String(A)` is a growable UTF-8 buffer backed by allocator `A`. Prefer `fmt` for templates and `String` for building byte-by-byte:

```abyss
String :: @import("std").string.String
Arena :: @import("std").allocator.Arena

main :: fn() {
    arena := Arena.new(256)
    s := String(Arena).new(&arena)
    s.push_str("Hello")
    s.push_char(' ')
    s.push_str("World")
    s.push_char('!')
    print(s.as_str())
    arena.destroy()
}
```

| Member | Signature | Notes |
| :--- | :--- | :--- |
| `new` | `fn(a &A) String(A)` | Empty buffer. |
| `of` | `fn(T type, alloc &A, value T) Self` | Format a value into a new buffer. |
| `push_str` | `fn(self &Self, s Str)` | Append bytes. |
| `push_char` | `fn(self &Self, c u8)` | Append one byte. |
| `push_codepoint` | `fn(self &Self, cp u32)` | Append a code point as UTF-8. |
| `push_u32` | `fn(self &Self, val u32)` | Append a decimal integer. |
| `append` | `fn(self &Self, value Str) &Self` | Append and return `self` for chaining. |
| `append_u32` | `fn(self &Self, value u32) &Self` | Append an integer and return `self`. |
| `reserve` | `fn(self &Self, needed u64)` | Ensure capacity. |
| `as_str` | `fn(self &Self) Str` | Borrow the bytes. |
| `len` | `u64` | Current byte length, accessed as `s.len`. |
| `mark` / `reset` | `fn(self &Self) u64` / `fn(self &Self, mark u64)` | Save and restore length. |
| `ptr_at` | `fn(self &Self, offset u64) &u8` | Pointer to a byte. |

Module-level helpers: `parse_u32(s Str) Maybe(u32)` parses decimal, `0x`, `0b`, and `0o` forms (with optional `_` separators), and `to_cstr(arena &Arena, s Str) &u8` returns a null-terminated copy.

## 6. `Convert`

`std/convert.Convert` holds the scalar-to-text routines that `fmt`, `String.of`, and `print` use. Reach for them when you are emitting source or want explicit control:

| Function | Signature | Notes |
| :--- | :--- | :--- |
| `unsigned64` | `fn(out &String, value u64)` | Decimal unsigned. |
| `signed64` | `fn(out &String, value i64)` | Decimal signed. |
| `unsigned128` / `signed128` | `fn(out &String, value u128)` / `i128` | Decimal wide integers. |
| `float64` | `fn(out &String, value f64)` | Float text. |
| `boolean` | `fn(out &String, value bool)` | `true`/`false`. |
| `quoted` | `fn(out &String, value Str)` | Wrap in quotes and escape. |
| `literal` | `fn(out &String, text Str)` | Emit a C string literal. |

`convert.decimal_value(text)` converts an already validated decimal token to `f64` in pure Abyss. It accepts a sign, digit separators, a fractional part and a signed decimal exponent. It caps the exponent magnitude at 400 and uses repeated floating-point operations. For input validation and range errors, use `io.parse`.

`convert.render(out, value, depth, debug)` specializes formatting for the value type. The last two arguments are compile-time values. Prefer `fmt` or `fmt_into` for application code.

## 7. ANSI Colors

`std/fmt.escape()` returns an `Escape` record of ANSI sequences. Each field is a `&u8` that prints as its escape text:

```abyss
fmt :: @import("std").fmt
write :: @import("std").io.write

main :: fn() {
    esc := fmt.escape()
    write(esc.fg_green)
    write("ok")
    write(esc.reset)
    print("")

    printf("{}{}warning{}{}\n", .(esc.fg_yellow, esc.bold, esc.reset, esc.dim))
}
```

Fields cover `reset`, `bold`, `dim`, `italic`, `underline`, `blink`, `reverse`, `hidden`, `strike`, foreground colors `fg_*`, and background colors `bg_*`, including bright variants.

## 8. `std/ascii`

`std/ascii` provides single-byte character predicates. Each is available both as a method on `Ascii` and as a free function:

```abyss
Ascii :: @import("std").ascii.Ascii

main :: fn() {
    print(Ascii.is_digit('7'))
    print(Ascii.to_upper('a'))
    print(Ascii.is_whitespace(' '))
}
```

| Function | Result |
| :--- | :--- |
| `is_digit`, `is_hex_digit`, `is_bin_digit`, `is_oct_digit` | Byte class tests. |
| `hex_digit_value` | Value of a hex digit as `u32`. |
| `is_alpha`, `is_alphanumeric` | Letter tests (`_` counts as a letter). |
| `is_whitespace`, `is_newline` | Space/tab and CR/LF tests. |
| `to_lower`, `to_upper` | ASCII case fold. |

---

[Previous: Collections](02-collections.md) | [Next: Filesystem & Paths →](04-fs-and-path.md)
