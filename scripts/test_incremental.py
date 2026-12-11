from pathlib import Path
import subprocess
import sys


def main(compiler, root):
    root.mkdir(parents=True, exist_ok=True)
    dependency = root / "dep" / "dep.a"
    dependency.parent.mkdir(exist_ok=True)
    dependency.write_text("value :: fn() i32 { 10 }\n")
    (root / "lib.a").write_text(
        "calc :: fn(seed i32) i32 {\n"
        "    n := seed\n"
        + "".join(f"    if n > {i} {{ n += {i} }}\n" for i in range(1, 35))
        + "    n\n}\n"
    )
    source = root / "main.a"
    seed = (
        'dep :: @import("./dep")\n'
        'lib :: @import("./lib")\n'
        'main :: fn() i32 { lib.calc(dep.value()) + 1 }\n'
    )
    source.write_text(seed)

    def build(*args, source="main.a", cached=True, ok=True):
        output = "incremental.out" if cached else "clean.out"
        flags = ["--incremental"] if cached else []
        result = subprocess.run(
            [compiler, "b", *flags, "--profile=tsv", *args, source, output],
            cwd=root, capture_output=True, timeout=20,
        )
        assert (result.returncode == 0) == ok, result.stderr
        phases = {
            fields[1]: int(fields[4])
            for line in result.stderr.decode().splitlines()
            if (fields := line.split("\t"))[0] == "phase"
        }
        return ((root / output).read_bytes() if ok else b""), phases

    initial, _ = build(cached=False)
    assert not (root / ".abyss").exists()
    cold, phases = build()
    assert cold == initial and phases["frontend/lex"] > 1
    hot, phases = build()
    assert hot == cold and "frontend/parse" not in phases and "backend/lower" not in phases

    source.write_text(seed.replace(" + 1", " + 2"))
    edited, phases = build()
    clean, clean_phases = build(cached=False)
    assert edited != hot and edited == clean
    assert phases["frontend/lex"] == 1, phases
    assert phases["backend/mem2reg"] < clean_phases["backend/mem2reg"], phases
    assert build("-O0")[0] == build("-O0", cached=False)[0]

    shadow = root / "dep.a"
    shadow.write_text("value :: fn() i32 { 42 }\n")
    fallback, _ = build()
    assert fallback != edited and fallback == build(cached=False)[0]
    shadow.unlink()
    assert build()[0] == edited
    dependency.write_text("value :: fn() i32 { true }\n")
    build(ok=False)
    dependency.write_text("value :: fn() i32 { 11 }\n")
    assert build()[0] == build(cached=False)[0]

    for path in (root / ".abyss/cache").rglob("*"):
        if path.is_file():
            path.write_bytes(path.read_bytes()[:11])
    recovered, phases = build()
    assert phases["frontend/lex"] > 1 and recovered == build(cached=False)[0]
    if sys.platform == "linux" and subprocess.check_output(["uname", "-m"]).strip() == b"x86_64":
        flags = ["--emit-obj", "--hosted"]
        elf, _ = build(*flags)
        assert elf.startswith(b"\x7fELF") and elf == build(*flags, cached=False)[0]
        assert "backend/lower" not in build(*flags)[1]

    (root / "volatile.a").write_text(
        'main :: fn() i32 { cmpt { print("evaluated again"), 0 } }\n'
    )
    for _ in range(2):
        _, phases = build(source="volatile.a")
        assert phases["comptime/air"] > 0, phases


if __name__ == "__main__":
    main(*(Path(value).resolve() for value in sys.argv[1:]))
