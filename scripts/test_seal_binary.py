import hashlib
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile


compiler, seal = (Path(arg).resolve() for arg in sys.argv[1:])
root = Path(__file__).resolve().parents[1]
examples = root / "pods/seal/examples/bytes"
proof = examples / "proof.seal"
differential = os.getenv("SEAL_SYMBOLIC_ONLY") != "1"
programs = {
    "invert": lambda x: 255 - x,
    "scale": lambda x: (8 * x) % 256,
    "flags": lambda x: 128 + ((x % 64) ^ 21),
}


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, timeout=30).stdout


def verify(image, spec, script=proof, error=None, *, module=None, timeout=5):
    cmd = [seal, "binary", image, spec, script, "--json"]
    if module:
        cmd.extend(["--module", module])
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    assert proc.returncode == (1 if error else 0), (cmd, proc)
    reply = json.loads(proc.stdout)
    assert reply["mode"] == "binary" and reply["ok"] == (error is None), reply
    if error:
        assert reply["code"] == error and reply["hint"], reply
    else:
        assert reply["symbol"] == spec.name.removesuffix(".spec.seal") and reply["address"] > 0, reply
        assert reply["contract"] == spec.read_text().strip()
        goal, = reply["goals"]
        assert goal["name"] == "result" and goal["proved"], reply
        assert bytes.fromhex(reply["bytes"]) in image.read_bytes(), reply
    return reply


def compile_both(work, src, gcc_flags=("-O2",)):
    name = src.stem
    obj, c = work / "out.o", work / "out.c"
    native, hosted = work / name, work / f"{name}-gcc"
    run(compiler, "b", "-O2", "--emit-obj", "--hosted", src, obj)
    run("bash", root / "scripts/link_object.sh", obj, "-o", native)
    run(compiler, "b", "-O2", src, c)
    run("gcc", *gcc_flags, "-fcf-protection=none", "-no-pie", c, "-o", hosted)
    return native, hosted


pairs = examples.parent / "pairs"


def signed(x):
    return x if x < 128 else x - 256


def fits(x):
    return -128 <= x <= 127


operations = {
    "add8": lambda x, y: (x + y) % 256,
    "sub8": lambda x, y: (x - y) % 256,
    "less8": lambda x, y: x < y,
    "equal8": lambda x, y: x == y,
    "min8": min,
    "max8": max,
    "sat_add": lambda x, y: min(255, x + y),
    "sat_sub": lambda x, y: max(0, x - y),
    "distance8": lambda x, y: abs(x - y),
    "carry8": lambda x, y: x + y > 255,
    "signed_lt": lambda x, y: signed(x) < signed(y),
    "overflow8": lambda x, y: not fits(signed(x) + signed(y)),
    "sub_overflow8": lambda x, y: not fits(signed(x) - signed(y)),
    "blend8": lambda x, y: (x & y) ^ ((x - y) % 256),
}


def exercise_pairs(work):
    assert set(operations) == {spec.name.removesuffix(".spec.seal") for spec in pairs.glob("*.spec.seal")}
    expected = bytes(op(x, y) for x in range(256) for y in range(256) for op in operations.values())
    native, hosted = compile_both(work, pairs / "arithmetic.a")
    for image in (native, hosted):
        if differential:
            assert run(image) == expected, image
        for name in operations:
            result = verify(image, pairs / f"{name}.spec.seal")
            assert result["inputs"] == 65536 and result["input_bits"] == 16 and result["width"] == 8
            assert result["method"] == "bdd" and result["steps"] > 0 and result["nodes"] > 0
            assert "counterexample" not in result, result

    spec = work / "wrong.spec.seal"
    for text, code in [
        ("pair add8 = add(x)", "S001"),
        ("pair add8 = add(x, z)", "S501"),
        ("pair add8 = add(x, y) extra", "S501"),
        ("pair add8 = " + "add(x," * 12 + "y" + ")" * 12, "S010"),
        ("byte add8 = x7 x6 x5 x4 x3 x2 x1 x0", "S503"),
    ]:
        spec.write_text(text)
        verify(native, spec, error=code)
    spec.write_text("pair sat_add = add(x, y)")
    for image in (native, hosted):
        err = verify(image, spec, error="S402")
        assert err["counterexample"] == {"x": 1, "y": 255, "expected": 0, "actual": 255}, err

    for text, witness in [
        ("pair min8 = select(eq(and(x,y),full),zero,select(lt(x,y),x,y))", (255, 255, 0, 255)),
        ("pair sub8 = sub(y,x)", (0, 1, 1, 255)),
        ("pair less8 = slt(x,y)", (0, 128, 0, 1)),
    ]:
        spec.write_text(text)
        err = verify(native, spec, error="S402")
        assert err["counterexample"] == dict(zip(("x", "y", "expected", "actual"), witness)), err
    equivalent = work / "add8.spec.seal"
    equivalent.write_text("pair add8 = select(or(x,y),add(x,y),sub(one,one))")
    verify(native, equivalent)

    bad_proof = work / "incomplete.seal"
    bad_proof.write_text("prove result by refl(machine)")
    err = verify(native, pairs / "min8.spec.seal", bad_proof, error="S201")
    assert "counterexample" not in err
    original = native.read_bytes()
    spec = pairs / "min8.spec.seal"
    code = bytes.fromhex(verify(native, spec)["bytes"])
    pos = code.index(bytes.fromhex("0f 83"))
    assert original.count(code) == 1
    mutant = work / "mutated-branch"
    for jump in ("0f 82", "0f 83 ff ff ff ff", "0f 83 01 00 00 00", "0f 83 7f 00 00 00", "0f 8a"):
        edit = bytes.fromhex(jump)
        changed = code[:pos] + edit + code[pos + len(edit):]
        mutant.write_bytes(original.replace(code, changed))
        err = verify(mutant, spec, error="S402" if jump == "0f 82" else "S503")
        if jump == "0f 82":
            assert err["counterexample"] == {"x": 0, "y": 1, "expected": 0, "actual": 1}, err
    print("PASS  Seal pair proofs on both backends, 14 functions, all 65536 pairs per function")


words = examples.parent / "words"
word_proof = words / "proof.seal"
maximum = 2**64 - 1
values = (
    0, 1, 2, 2**15 - 1, 2**15, 2**16 - 1, 2**16, 2**31 - 1, 2**31, 2**32 - 1, 2**32,
    0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 2**63 - 1, 2**63, maximum - 1, maximum,
)
word_ops = {
    "add16": lambda x, y: x + y,
    "sub16": lambda x, y: x - y,
    "min16": min,
    "sat16": lambda x, y: min(65535, x + y),
    "add32": lambda x, y: x + y,
    "sub32": lambda x, y: x - y,
    "blend32": lambda x, y: (x & y) ^ (x - y),
    "max32": max,
    "add64": lambda x, y: x + y,
    "sub64": lambda x, y: x - y,
    "min64": min,
    "sat64": lambda x, y: min(maximum, x + y),
    "distance64": lambda x, y: abs(x - y),
    "high64": lambda x, y: x >> 63,
    "carry64": lambda x, y: x + y > maximum,
    "signed64": lambda x, y: (x ^ 2**63) < (y ^ 2**63),
    "wide64": lambda x, y: 2**32,
}


def exercise_contracts(work, *images):
    specs = examples.parent / "contracts"
    spec = work / "add64.spec.seal"
    for image in images:
        for path in sorted(specs.glob("*.spec.seal")):
            reply = verify(image, path, word_proof)
            sample = reply["admitted"]
            x, y = sample["x"], sample["y"]
            assert (y < x if path.name.removesuffix(".spec.seal") == "sub16" else x + y <= maximum)
        spec.write_text("pair u64 add64 requires and(eq(x,full),eq(y,one)) ensures eq(result,zero)")
        assert verify(image, spec, word_proof)["admitted"] == {"x": maximum, "y": 1}
        spec.write_text("pair u64 add64 requires eq(x,full) ensures eq(result,x)")
        witness = verify(image, spec, word_proof, "S402")["counterexample"]
        assert witness == {"x": maximum, "y": 1, "expected": 1, "actual": 0, "result": 0}
        spec.write_text("pair u64 add64 requires eq(x,full) = x")
        witness = verify(image, spec, word_proof, "S402")["counterexample"]
        assert witness == {"x": maximum, "y": 1, "expected": maximum, "actual": 0}

    for clause, code in [
        ("requires lt(x,x) = x", "S505"),
        ("requires and(lt(x,y),lt(y,x)) ensures eq(result,x)", "S505"),
        ("requires zero ensures eq(result,zero)", "S505"),
        ("requires x = x", "S501"),
        ("requires eq(result,x) = x", "S501"),
        ("ensures add(result,x)", "S501"),
        ("ensures eq(x,x)", "S501"),
        ("= result", "S501"),
        ("ensures eq(result,x) requires zero", "S501"),
    ]:
        spec.write_text("pair u64 add64 " + clause)
        verify(images[0], spec, word_proof, code)
    print("PASS  Seal guarded word contracts, nonempty domains and symbolic counterexamples")


def exercise_words(work):
    assert set(word_ops) == {spec.name.removesuffix(".spec.seal") for spec in words.glob("*.spec.seal")}
    expected = []
    for x in values:
        for y in values:
            for name, op in word_ops.items():
                mask = 2**int(name[-2:]) - 1
                expected.append(op(x & mask, y & mask) & mask)

    native, hosted = compile_both(work, words / "words.a")
    for image in (native, hosted):
        if differential:
            assert list(map(int, run(image).splitlines())) == expected, image
        for name in word_ops:
            report = verify(image, words / f"{name}.spec.seal", word_proof)
            width = int(name[-2:])
            assert report["method"] == "bdd" and report["width"] == width
            assert report["input_bits"] == 2 * width and report["inputs"] == 2**(2 * width)
            assert 0 <= report["steps"] <= 32768
            if name == "wide64":
                assert report["nodes"] == 0, report
            elif name == "high64":
                assert 0 < report["nodes"] < width * 2, report
            else:
                assert report["nodes"] >= width * 2, report
            assert "counterexample" not in report

    exercise_contracts(work, native, hosted)
    spec = work / "wrong.spec.seal"
    for text, witness in [
        ("pair u64 high64 = 0", (2**63, 0, 0, 1)),
        ("pair u64 wide64 = 18446744073709551615", (0, 0, maximum, 2**32)),
        ("pair u64 sat64 = add(x,y)", (1, maximum, 0, maximum)),
        ("pair u64 add64 = select(eq(and(x,y),full),zero,add(x,y))", (maximum, maximum, 0, maximum - 1)),
    ]:
        spec.write_text(text)
        error = verify(native, spec, word_proof, error="S402")
        assert error["counterexample"] == dict(zip(("x", "y", "expected", "actual"), witness)), error

    for text, code in [
        ("pair u128 add64 = add(x,y)", "S501"),
        ("pair u16 high64 = zero", "S503"),
        ("pair u16 add16 = 65536", "S501"),
        ("pair u64 add64 = 18446744073709551616", "S501"),
        ("pair u64 add64 = 12 34", "S501"),
        ("pair u64 add64 = " + "add(" * 11 + "x" + ",y)" * 11, "S010"),
    ]:
        spec.write_text(text)
        verify(native, spec, word_proof, error=code)

    spec = words / "add64.spec.seal"
    script = work / "conversion.seal"
    script.write_text("solve := fn(circuit) bdd(circuit) prove result by solve(machine)")
    result = verify(native, spec, script)
    for text, code in [
        ("prove result by machine", "S201"),
        ("prove result by bdd(bdd(machine))", "S201"),
        ("prove result by bdd(machine) prove result by bdd(machine)", "S102"),
        ("prove result by ?", "S400"),
        ("prove result by new_axiom(machine)", "S403"),
        ("prove result by bdd(machine) goal fake : machine", "S403"),
    ]:
        script.write_text(text)
        verify(native, spec, script, error=code)

    original = native.read_bytes()
    code = bytes.fromhex(result["bytes"])
    opcode = bytes.fromhex("4d 03 d0")
    assert original.count(code) == 1 and code.count(opcode) == 1
    mutant = work / "truncated"
    mutant.write_bytes(original.replace(code, code.replace(opcode, bytes.fromhex("45 03 d0"))))
    failure = verify(mutant, spec, word_proof, error="S402")
    example = failure["counterexample"]
    assert example["expected"] == (example["x"] + example["y"]) & maximum
    assert example["actual"] == example["expected"] & 0xFFFFFFFF
    assert example["expected"] > 0xFFFFFFFF
    spec = words / "wide64.spec.seal"
    code = bytes.fromhex(verify(native, spec, word_proof)["bytes"])
    wide = (2**32).to_bytes(8, "little")
    assert code.count(wide) == 1 and original.count(code) == 1
    mutant.write_bytes(original.replace(code, code.replace(wide, bytes(8))))
    failure = verify(mutant, spec, word_proof, error="S402")
    assert failure["counterexample"] == {"x": 0, "y": 0, "expected": 2**32, "actual": 0}
    print("PASS  Seal symbolic u16/u32/u64 proofs on both backends, 17 functions and wide counterexamples")


def exercise_reads(work):
    reads = examples.parent / "reads"
    native, hosted = compile_both(work, reads / "reads.a")
    expected = []
    for value in range(256):
        data = bytes((value + i) % 256 for i in range(16))
        for x in range(16):
            expected.append(data[x])
            if x < 15:
                expected.append(data[x + 1])
            expected.append(data[x])
            if x < 8:
                expected.append(data[x * 2])
            expected.append(data[x])

    spec = work / "read_at.spec.seal"
    for image in (native, hosted):
        if differential:
            assert list(map(int, run(image).splitlines())) == expected
        for path in sorted(reads.glob("*.spec.seal")):
            reply = verify(image, path, word_proof)
            assert reply["method"] == "bdd" and reply["input_bits"] == 72
            assert reply["width"] == 64 and reply["inputs"] == 2**72
            access = reply["read"]
            assert access["length"] == 16 and access["size"] == 1
            assert 0 <= access["pc"] < len(bytes.fromhex(reply["bytes"]))
            if path.name.removesuffix(".spec.seal") == "read_masked":
                assert "admitted" not in reply
            else:
                assert reply["admitted"]["x"] == int(path.name.removesuffix(".spec.seal") == "read_previous")

        for size in (1, 15, 16, 17, 2**32 + 1):
            spec.write_text(f"read read_at length {size} requires eq(x,{size - 1})")
            assert verify(image, spec, word_proof)["admitted"] == {"x": size - 1}
            spec.write_text(f"read read_at length {size} requires eq(x,{size})")
            err = verify(image, spec, word_proof, "S402")
            assert err["counterexample"] == {"x": size, "offset": size, "length": size}
        for name, guard, index, offset in [
            ("read_at", "lt(x,17)", 16, 16),
            ("read_next", "lt(x,16)", 15, 16),
            ("read_previous", "lt(x,17)", 0, maximum),
            ("read_even", "lt(x,9)", 8, 16),
            ("read_at", "eq(x,full)", maximum, maximum),
        ]:
            spec.write_text(f"read {name} length 16 requires {guard} ensures eq(result,result)")
            err = verify(image, spec, word_proof, "S402")
            assert err["counterexample"] == {"x": index, "offset": offset, "length": 16}, err
            assert "Out-of-bounds" in err["message"]
        spec.write_text("read read_at length 16 requires lt(x,16) ensures eq(result,0)")
        err = verify(image, spec, word_proof, "S402")
        assert err["counterexample"] == {"x": 0, "offset": 0, "length": 16, "byte": 1, "result": 1}
        spec.write_text("read read_at length 16 requires lt(x,16) ensures eq(offset,add(x,1))")
        assert verify(image, spec, word_proof, "S402")["counterexample"]["offset"] == 0

    for text, code in [
        ("read read_at length 0", "S501"),
        ("read read_at length x", "S501"),
        ("read read_at length full", "S501"),
        ("read read_at length 18446744073709551616", "S501"),
        ("read read_at length 16 requires eq(byte,0)", "S501"),
        ("read read_at length 16 requires lt(offset,16)", "S501"),
        ("read read_at length 16 requires eq(x,y)", "S501"),
        ("read read_at length 16 requires lt(x,0)", "S505"),
        ("read read_at length 16 ensures eq(result,y)", "S501"),
        ("pair u64 read_at ensures eq(result,byte)", "S501"),
        ("pair u64 read_at = x", "S503"),
        ("read add64 length 16", "S503"),
    ]:
        spec.write_text(text)
        verify(work / "words" if "add64" in text else native, spec, word_proof, code)

    spec = reads / "read_at.spec.seal"
    original = native.read_bytes()
    code = bytes.fromhex(verify(native, spec, word_proof)["bytes"])
    assert original.count(code) == 1
    mutant = work / "changed-read"
    for before, after in [
        ("4c 8b d7", "44 8b d7"),
        ("47 0f b6 14 02", "47 0f b6 14 0a"),
        ("47 0f b6 14 02", "47 0f b6 14 00"),
        ("47 0f b6 14 02", "47 0f b7 14 02"),
        ("47 0f b6 14 02", "47 88 14 02 90"),
    ]:
        assert code.count(bytes.fromhex(before)) == 1
        changed = code.replace(bytes.fromhex(before), bytes.fromhex(after))
        mutant.write_bytes(original.replace(code, changed))
        verify(mutant, spec, word_proof, "S503")
    twice = bytes.fromhex("4c 8b d7 4c 8b c6 47 0f b6 0c 02 47 0f b6 04 02 8b c0 c3")
    assert len(twice) == len(code)
    mutant.write_bytes(original.replace(code, twice))
    verify(mutant, spec, word_proof, "S503")
    scaled = code.replace(bytes.fromhex("47 0f b6 14 02"), bytes.fromhex("47 0f b6 14 42"))
    mutant.write_bytes(original.replace(code, scaled))
    result = verify(mutant, spec, word_proof, "S402")
    assert result["counterexample"] == {"x": 8, "offset": 16, "length": 16}, result
    displaced = bytes.fromhex("0f b6 84 37 ff ff ff ff 48 89 c0 48 89 c0 8b c0 8b c0 c3")
    assert len(displaced) == len(code)
    mutant.write_bytes(original.replace(code, displaced))
    result = verify(mutant, spec, word_proof, "S402")
    assert result["counterexample"] == {"x": 0, "offset": maximum, "length": 16}, result
    print("PASS  Seal bounds and returned bytes for five linked reads on both backends")


def buffer_outputs():
    expected = bytearray()
    for seed in range(256):
        initial = bytes((seed + 37 * n) % 256 for n in range(16))
        for x in range(16):
            for y in range(16):
                data = bytearray(initial)
                if x < y:
                    data[x] = data[y]
                expected.extend(data)
                data[x] = initial[x]
                data[x], data[y] = data[y], data[x]
                expected.extend(data)
                data[x] = data[y]
                expected.extend(data)
                data[x] = data[y] = 42
                expected.extend(data)
    return expected


def exercise_buffers(work):
    folder = examples.parent / "buffers"
    native, hosted = compile_both(work, folder / "buffers.a")
    expected = buffer_outputs()
    swap = folder / "swap.spec.seal"
    guard = "requires and(lt(x,16),lt(y,16))"
    effects = "ensures store(x,old(y)),store(y,old(x))"
    spec = work / "swap.spec.seal"
    for image in (native, hosted):
        if differential:
            assert run(image) == expected
        for path in sorted(folder.glob("*.spec.seal")):
            reply = verify(image, path, word_proof)
            assert reply["method"] == "bdd" and reply["input_bits"] == 128
            assert reply["inputs"] == 2**128 and "read" not in reply
            assert reply["admitted"] == {"x": 0, "y": 0}
            buf = reply["buffer"]
            assert buf["length"] == 16 and buf["probe_bits"] == 64 and buf["size"] == 1
            pcs = [a["pc"] for a in buf["accesses"]]
            assert pcs == sorted(set(pcs)) and max(pcs) < len(bytes.fromhex(reply["bytes"]))
            if path == swap:
                assert buf["symbolic_bits"] == 216 and buf["initial_bytes"] == 3
                assert [a["kind"] for a in buf["accesses"]] == ["read", "read", "write", "write"]
                assert 0 < reply["steps"] < 32768
        branch = work / "copy_if_less.spec.seal"
        branch.write_text("buffer copy_if_less length 16 requires eq(x,full) ensures unchanged")
        verify(image, branch, word_proof)
        for condition, effect, failure in [
            ("lt(y,17)", "unchanged", "read"),
            ("lt(y,16)", "unchanged", "postcondition"),
            ("eq(x,full)", "when(lt(y,x),store(x,old(y)))", "store"),
            ("eq(y,full)", "when(eq(x,y),store(x,old(y)))", "read"),
        ]:
            branch.write_text(f"buffer copy_if_less length 16 requires {condition} ensures {effect}")
            witness = verify(image, branch, word_proof, "S402")["counterexample"]
            assert witness["failure"] == failure, witness
        spec.write_text(f"buffer swap length 16 {guard} ensures store(y,old(x)),store(x,old(y))")
        verify(image, spec, word_proof)
        spec.write_text("buffer swap length 16 requires and(lt(x,16),eq(x,y)) ensures unchanged")
        verify(image, spec, word_proof)
        spec.write_text(f"buffer swap length 1 requires and(eq(x,0),eq(y,0)) {effects}")
        verify(image, spec, word_proof)
        spec.write_text(f"buffer swap length 4294967297 requires and(eq(x,4294967296),eq(y,0)) {effects}")
        assert verify(image, spec, word_proof)["admitted"]["x"] == 2**32

        for name, condition, op, offset in [
            ("swap", "and(lt(x,17),lt(y,16))", "read", 16),
            ("swap", "and(eq(y,full),eq(x,0))", "read", maximum),
            ("put_byte", "lt(x,17)", "write", 16),
            ("copy_byte", "and(eq(x,16),eq(y,15))", "write", 16),
        ]:
            spec.write_text(f"buffer {name} length 16 requires {condition} ensures unchanged")
            err = verify(image, spec, word_proof, "S402")
            w = err["counterexample"]
            assert w["failure"] == op and w["offset"] == offset, err
            assert {"kind": op, "pc": w["pc"]} in err["buffer"]["accesses"]
            assert "Do not execute" in err["hint"]

        spec.write_text(f"buffer copy_back length 16 {guard} {effects}")
        w = verify(image, spec, word_proof, "S402")["counterexample"]
        initial = {cell["offset"]: cell["byte"] for cell in w["initial"]}
        assert w["failure"] == "postcondition" and w["offset"] == w["y"] != w["x"]
        assert w["expected"] == initial[w["x"]] != initial[w["y"]] == w["actual"]
        spec.write_text(f"buffer swap length 16 {guard} ensures unchanged")
        w = verify(image, spec, word_proof, "S402")["counterexample"]
        assert w["failure"] == "postcondition" and w["x"] != w["y"]

    for post, failure in [("store(16,0)", "store"), ("store(x,old(16))", "old")]:
        spec.write_text(f"buffer swap length 16 {guard} ensures {post}")
        w = verify(native, spec, word_proof, "S402")["counterexample"]
        assert w["failure"] == failure and w["offset"] == 16

    for suffix, code in [
        ("length 0 ensures unchanged", "S501"),
        ("length 16 requires eq(x,y)", "S001"),
        ("length 16 requires lt(x,x) ensures unchanged", "S505"),
        ("length 16 requires eq(result,x) ensures unchanged", "S501"),
        ("length 16 ensures store(x,256)", "S501"),
        ("length 16 ensures store(x,y)", "S501"),
        ("length 16 ensures when(x,store(x,0))", "S501"),
        ("length 16 ensures when(lt(x,y),store(x,0)", "S001"),
        ("length 16 ensures store(x,old(result))", "S501"),
        ("length 16 ensures unchanged, store(x,0)", "S501"),
        ("length 16 ensures store(x,old(y)),", "S001"),
        ("length 16 ensures " + ",".join(["store(x,0)"] * 17), "S010"),
    ]:
        spec.write_text("buffer swap " + suffix)
        verify(native, spec, word_proof, code)

    original = native.read_bytes()
    code = bytes.fromhex(verify(native, swap, word_proof)["bytes"])
    assert original.count(code) == 1
    mutant = work / "changed-buffer"

    def change(before, after, error):
        before, after = bytes.fromhex(before), bytes.fromhex(after)
        assert len(before) == len(after) and code.count(before) == 1
        mutant.write_bytes(original.replace(code, code.replace(before, after)))
        return verify(mutant, swap, word_proof, error)

    for before, after in [
        ("4c 8b d7", "44 8b d7"),
        ("4f 8d 04 02", "47 8d 04 02"),
        ("45 0f b6 18", "45 0f b7 18"),
        ("45 88 08", "41 88 08"),
        ("45 88 08", "45 89 08"),
        ("45 88 08", "45 88 09"),
        ("45 0f b6 c9", "75 02 89 c0"),
    ]:
        change(before, after, "S503")

    w = change("45 88 1a", "45 88 0a", "S402")["counterexample"]
    assert w["failure"] == "postcondition" and w["expected"] != w["actual"]
    w = change("45 0f b6 c9", "c6 47 00 2a", "S402")["counterexample"]
    assert w["offset"] == 0 and 0 not in (w["x"], w["y"]) and w["actual"] == 42
    w = change("45 0f b6 c9", "c6 47 10 2a", "S402")["counterexample"]
    assert w["failure"] == "write" and w["offset"] == 16
    bad = work / "spoof.seal"
    bad.write_text("prove result by refl(machine)")
    verify(native, swap, bad, "S201")
    print("PASS  Seal whole-buffer updates, aliasing, read-after-write and frame checks on both backends")


def exercise_branches(work):
    folder = examples.parent / "branches"
    flags = ("-Os", "-fno-if-conversion", "-fno-if-conversion2")
    native, hosted = compile_both(work, folder / "branches.a", flags)
    for image in (native, hosted):
        if differential:
            assert run(image).strip() == b"branches OK"
        choose = verify(image, folder / "choose.spec.seal", word_proof)
        pcs = [event["pc"] for event in choose["buffer"]["accesses"]]
        assert len(set(pcs)) < len(pcs)
        verify(image, folder / "nested.spec.seal", word_proof)
        spec = work / "nested.spec.seal"
        spec.write_text("buffer nested length 16 requires eq(y,full) ensures unchanged")
        verify(image, spec, word_proof)
        spec.write_text("buffer nested length 16 ensures unchanged")
        w = verify(image, spec, word_proof, "S402")["counterexample"]
        assert w["failure"] == "postcondition" and w["x"] < w["y"] < 16
        spec.write_text("buffer choose length 16 requires and(lt(x,16),lt(y,16)) ensures store(x,23),store(y,23)")
        w = verify(image, spec, word_proof, "S402")["counterexample"]
        assert w["x"] < w["y"] and w["actual"] == 11 and w["expected"] == 23
    original = native.read_bytes()
    spec = folder / "nested.spec.seal"
    code = bytes.fromhex(verify(native, spec, word_proof)["bytes"])
    assert code[-5] == 0xe9 and original.count(code) == 1
    mutant = work / "cycle"
    mutant.write_bytes(original.replace(code, code[:-4] + (-5).to_bytes(4, "little", signed=True)))
    verify(mutant, spec, word_proof, "S503")
    print("PASS  Seal nested guards, shared memory after joins and rejection of cycles")


def exercise_transfers(work):
    folder = examples.parent / "transfers"
    native, hosted = compile_both(work, folder / "transfer.a", ("-Os", "-fno-tree-loop-distribute-patterns"))
    script = folder / "proof.seal"
    reports = {}
    for image, names in [(native, ("mem_copy", "mem_move")), (hosted, ("copy_bytes", "move_bytes"))]:
        if differential:
            assert run(image) == b""
        for index, name in enumerate(names):
            r = verify(image, folder / f"{name}.spec.seal", script)
            reports[name] = r
            assert r["inputs"] == 2**64 and r["input_bits"] == 64
            assert r["steps"] <= 65536 * (1 + index)
            loop = r["loop"]
            assert loop["induction"] == "hol-u64" and loop["symbolic_bits"] == 216
            assert loop["regions"] == ["dest", "source"]
            assert loop["head"] < loop["load"] < loop["store"] < loop["back"]
            assert loop.get("returns") == ("dest" if image == hosted else None)
            assert "read" in loop["obligations"]
            if index:
                assert loop["aliasing"] == "overlap" and "overlap" in loop["obligations"]
                reverse = loop["reverse"]
                assert reverse["variant"] == "i" and reverse["invariant"] == "suffix"
                assert reverse["head"] < reverse["load"] < reverse["store"] < reverse["back"]
                assert reverse["counter"] == ("rdx" if image == hosted else "r11")
            else:
                assert loop["aliasing"] == "disjoint" and "reverse" not in loop
                assert loop["invariant"] == "copied" and loop["where"] == "within"

    def change(name, before, after, error):
        image = native if name.startswith("mem_") else hosted
        original = image.read_bytes()
        code = bytes.fromhex(reports[name]["bytes"])
        before, after = bytes.fromhex(before), bytes.fromhex(after)
        assert len(before) == len(after) and code.count(before) == original.count(code) == 1
        mutant = work / "changed-transfer"
        mutant.write_bytes(original.replace(code, code.replace(before, after)))
        return verify(mutant, folder / f"{name}.spec.seal", script, error)

    for name, before, after in [
        ("copy_bytes", "8a 0c 06", "8a 0c 07"),
        ("copy_bytes", "88 0c 07", "88 0c 06"),
        ("copy_bytes", "48 89 f8", "48 89 f0"),
        ("move_bytes", "48 39 fe", "48 39 f6"),
        ("move_bytes", "48 39 fe", "40 39 fe"),
        ("move_bytes", "8a 04 16", "8a 04 17"),
        ("move_bytes", "88 04 17", "88 04 16"),
        ("mem_move", "0f 86 08", "0f 8e 08"),
        ("mem_move", "e9 db ff", "e9 dc ff"),
    ]:
        change(name, before, after, "S503")

    w = change("mem_move", "0f 86 08", "0f 87 08", "S402")["counterexample"]
    assert w["failure"] == "entry"
    w = change("copy_bytes", "8a 0c 06", "8a 0c 46", "S402")["counterexample"]
    assert w["failure"] == "read" and w["read"] >= w["n"]
    w = change("move_bytes", "48 ff ca", "48 ff c2", "S402")["counterexample"]
    assert w["direction"] == "backward" and w["failure"] in {"bounds", "limit", "progress"}
    w = change("move_bytes", "8a 0c 06", "8a 4e 00", "S402")["counterexample"]
    assert w["direction"] == "forward" and w["failure"] in {"overlap", "preservation"}
    other = work / "mem_copy.spec.seal"
    other.write_text("loop mem_copy invariant prefix(r11),suffix(r11) ensures move")
    verify(native, other, script, "S503")
    other.write_text("loop mem_copy invariant prefix(r11) ensures move")
    verify(native, other, script, "S501")
    other.write_text("loop mem_copy invariant prefix(r11) ensures copy returns dest")
    verify(native, other, script, "S503")

    local = work / "custom.seal"
    copy = folder / "mem_copy.spec.seal"
    for constraint, byte, code in [
        ("lt(n,n)", "old", "S402"),
        ("le(i,n)", "old", "S402"),
        ("le(i,n)", "source", "S402"),
        ("eq(i,sub(i,i))", "select(lt(q,i),source,old)", "S402"),
        ("i", "old", "S506"),
        ("le(i,n)", "add(q,old)", "S506"),
        ("le(i,n)", "lt(i,n)", "S506"),
        ("le(i,n)", "select(n,old,source)", "S506"),
        ("le(i,n)", "lt(i)", "S103"),
        ("le(i,n)", "assume(old)", "S201"),
    ]:
        local.write_text(f"within := fn(i,n) {constraint} copied := fn(i,n,q,old,source) {byte} prove result by bdd(machine)")
        err = verify(native, copy, local, code)
        if code == "S402":
            assert err["counterexample"]["failure"] in {"entry", "preservation", "invariant", "exit"}
    lib = work / "predicates.seal"
    lib.write_text("import loops within := fn(i,n) not(lt(n,i)) copied := fn(i,n,q,a,b) prefix(i,n,q,a,b)")
    local.write_text("import predicates prove result by bdd(machine)")
    verify(native, copy, local, module=lib)
    print("PASS  Seal HOL induction, custom invariants and two-region copy and move on both backends")


def exercise_loops(work):
    folder = examples.parent / "loops"
    native, hosted = compile_both(work, folder / "fill.a", ("-Os", "-fno-tree-loop-distribute-patterns"))
    for image, symbol, counter in [(native, "mem_set", "r11"), (hosted, "fill", "rax")]:
        if differential:
            assert run(image).strip() == b"fill OK"
        spec = folder / f"{symbol}.spec.seal"
        report = verify(image, spec, word_proof)
        assert report["inputs"] == 2**72 and report["input_bits"] == 72
        assert report["method"] == "bdd" and 0 < report["steps"] < 65536
        loop = report["loop"]
        assert loop["induction"] == "hol-u64"
        assert loop["invariant"] == "prefix" and loop["counter"] == counter
        assert loop["variant"] == "n - i" and loop["symbolic_bits"] == 208
        assert loop["head"] < loop["store"] < loop["back"] < len(bytes.fromhex(report["bytes"]))
        assert set(loop["obligations"]) == {"entry", "bounds", "progress", "limit", "preservation", "exit"}
        bad = work / f"{symbol}.spec.seal"
        bad.write_text(spec.read_text().replace("fill(value)", "fill(0)"))
        w = verify(image, bad, word_proof, "S402")["counterexample"]
        assert w["failure"] == "preservation" and w["probe"] == w["i"] and w["value"] != 0, w

    spec = folder / "mem_set.spec.seal"
    module = work / "helper.seal"
    module.write_text("solve := fn(convert,input) convert(input)")
    script = work / "prefix.seal"
    script.write_text("import helper prove result by solve(bdd,machine)")
    verify(native, spec, script, module=module)
    module.write_text("solve := fn(convert,input) input")
    verify(native, spec, script, "S201", module=module)
    original = native.read_bytes()
    code = bytes.fromhex(verify(native, spec, word_proof)["bytes"])
    assert original.count(code) == 1
    mutant = work / "changed-loop"

    def change(before, after, error):
        before, after = bytes.fromhex(before), bytes.fromhex(after)
        assert len(before) == len(after) and code.count(before) == 1
        mutant.write_bytes(original.replace(code, code.replace(before, after)))
        return verify(mutant, spec, word_proof, error)

    for before, after, failure in [
        ("41 bb 00", "41 bb 01", "entry"),
        ("0f 82", "0f 86", "bounds"),
        ("0f 82", "0f 8c", "exit"),
        ("49 83 c3 01", "49 83 c3 00", "progress"),
        ("49 83 c3 01", "49 83 c3 02", "limit"),
        ("47 88 04", "47 88 0c", "preservation"),
        ("47 88 04 1a", "47 88 04 5a", "bounds"),
    ]:
        w = change(before, after, "S402")["counterexample"]
        assert w["failure"] == failure, (before, w)
        if failure == "exit":
            assert w["n"] >= 2**63 and w["i"] < w["n"]
        if failure == "bounds":
            assert w["offset"] >= w["n"]
        if failure == "progress":
            assert w["next"] == w["i"] < w["n"]
    for before, after in [
        ("48 83 ec 10", "48 83 ec 20"),
        ("c9 c3", "c9 90"),
        ("e9 e8 ff ff ff", "e9 e9 ff ff ff"),
        ("e9 e8 ff ff ff", "e9 00 00 00 00"),
        ("0f 82 02", "0f 82 03"),
        ("49 83 c3 01", "49 83 c1 01"),
        ("47 88 04", "47 8a 04"),
    ]:
        change(before, after, "S503")
    w = change("49 83 c3 01", "41 83 c3 01", "S402")["counterexample"]
    assert w["failure"] == "progress" and w["i"] >= 2**32 - 1 and w["next"] <= w["i"]
    change("0f 82", "0f 85", None)
    for old, new, error in [
        ("r11", "rsp", "S501"),
        ("r11", "r9", "S503"),
        ("value", "256", "S501"),
        ("value", "x", "S501"),
        ("invariant", "assume", "S001"),
        ("prefix", "unknown", "S001"),
        ("ensures fill(value)", "", "S001"),
    ]:
        bad.write_text(spec.read_text().replace(old, new))
        verify(native, bad, word_proof, error)
    print("PASS  Seal inductive byte fill on both backends, loop obligations and broken invariants")


def exercise_functions(work):
    folder = examples.parent / "functions"
    script = examples.parent / "words/proof.seal"
    src = folder / "functions.a"
    obj = work / "functions.o"
    image = work / "functions"
    run(compiler, "b", "-O2", "--emit-obj", "--hosted", src, obj)
    run("bash", root / "scripts/link_object.sh", obj, "-o", image)
    if differential:
        run(image)
    results = {}
    std_specs = root / "pods/std/seal/specs"
    for spec in [*sorted(folder.glob("*.spec.seal")), std_specs / "arena_alloc.spec.seal",
                 std_specs / "arena_reset.spec.seal"]:
        report = verify(image, spec, script, timeout=20)
        assert report["method"] == "vcgen"
        for member in report["manifest"]:
            assert bytes.fromhex(member["bytes"]) in image.read_bytes()
            assert member["checks"] and member["instructions"]
        results[report["symbol"]] = report
    zero = results["mem_zero"]
    fill, caller = zero["manifest"]
    edge, = zero["calls"]
    assert edge["kind"] == "summary" and edge["target"] == fill["symbol"] == "mem_set"
    assert edge["address"] == fill["address"] and fill["loops"] == 1
    assert len(results["advance_twice"]["calls"]) == 2
    assert results["passes"]["manifest"][0]["loops"] == 2
    assert results["arena_reset"]["manifest"][0]["loops"] == 1
    arena = results["arena_alloc"]
    assert len(bytes.fromhex(arena["bytes"])) > 192
    assert arena["nodes"] < 20000, arena["nodes"]
    edges = arena["calls"]
    assert [edge["target"] for edge in edges] == [
        "arena_fits", "new", "alloc", "malloc", "alloc", "dyn_free", "free", "free"
    ]
    assert [e["target"] for e in arena["dispatches"]] == ["alloc", "alloc", "free"]
    assert edges[2]["address"] == edges[4]["address"]
    assert edges[6]["address"] != edges[7]["address"]
    assert [edge["target"] for edge in edges if edge["kind"] == "runtime"] == ["malloc", "free"]
    bad = work / "bad.spec.seal"

    def reject(text, error, obligation=None, binary=image):
        bad.write_text(text)
        error_report = verify(binary, bad, script, error, timeout=20)
        if obligation:
            assert error_report["obligation"] == obligation and error_report["pc"] > 0, error_report
        if error == "S402":
            for value in error_report["counterexample"]:
                assert isinstance(value["value"], str) and 0 <= int(value["value"]) < 2**64
        return error_report

    transfer = results["transfer"]["contract"]
    reject(transfer.replace("region(d,2)", "region(d,1)"), "S402", "bounds")
    reject(transfer.replace("modifies(b,0,4)", ""), "S402", "frame")
    reject(transfer.replace("disjoint(a,b)", "disjoint(a,a)"), "S503", "disjoint")
    reject(transfer.replace("load64(a,0)", "load64(a,1)"), "S402", "spec_bounds")
    high = transfer.replace("ensures eq(result,old(load64(a,0)))",
                            "requires eq(x,18446744073709551615) ensures eq(x,0)")
    failure = reject(high, "S402", "ensures")
    assert {"name": "x", "value": str(2**64 - 1)} in failure["counterexample"]
    reject(high.replace("18446744073709551615", str(2**64)), "S501")
    reject(transfer + " requires lt(x,x)", "S505")
    reject(transfer + " ensures store32(b,0)", "S501")
    reject(transfer + " fn transfer() ensures 1", "S501")
    reject(zero["contract"].split("\n\n")[1], "S503", "call_target")
    reject(zero["contract"].replace("variant sub(n,r11)", "variant r11"), "S402", "variant")
    reject(zero["contract"].replace("fill(d,0,n)", "fill(d,1,n)"), "S402", "ensures")
    chain = results["advance_twice"]["contract"]
    reject(chain[:chain.rindex("requires")] + chain[chain.rindex("ensures eq"):], "S402", "call_pre")
    reject(arena["contract"].replace("runtime(libc)", ""), "S503", "call_target")
    reject(arena["contract"].replace("slot(ops,0,alloc,malloc)", ""), "S503", "call_target")
    reject(arena["contract"].replace("slot(ops,16,free,free)", "slot(ops,0,free,free)"), "S503", "layout")
    reject(arena["contract"].replace("alloc,malloc", "alloc"), "S502")
    reject(arena["contract"].replace("alloc,malloc", "alloc,absent"), "S502")
    reject(arena["contract"].replace("requires not null(ops)", ""), "S402", "bounds")
    reject(results["arena_reset"]["contract"].replace("variant tail", "variant 1"), "S503", "variant")

    def mutate(name, old, new, error, obligation):
        report = results[name]
        code = bytes.fromhex(report["bytes"])
        original = image.read_bytes()
        assert original.count(code) == code.count(old) == 1 and len(old) == len(new)
        mutant = work / "changed"
        mutant.write_bytes(original.replace(code, code.replace(old, new)))
        reject(report["contract"], error, obligation, mutant)

    at = edge["pc"] - caller["address"]
    opcode = bytes.fromhex(caller["bytes"])[at:at+5]
    assert opcode[0] == 0xe8
    mutate("mem_zero", opcode, bytes.fromhex("e800000000"), "S503", "call_target")
    mutate("mem_zero", bytes.fromhex("488b5df8"), bytes.fromhex("488b5df0"),
           "S402", "abi_callee_saved")
    mutate("mem_zero", bytes.fromhex("4883ec20"), bytes.fromhex("4883ec28"),
           "S503", "abi_alignment")
    mutate("mem_eq", bytes.fromhex("0f840f000000"), bytes.fromhex("0f850f000000"),
           "S402", "early_return")
    print("PASS  Seal linked call summaries, object frames, loop cuts and allocator paths")


def exercise_string_ops(work):
    assembly = work / "stores.S"
    binary = work / "stores"
    spec = work / "stores.spec.seal"

    def link(body, helper=""):
        assembly.write_text(".text\n.globl stores\n.type stores,@function\nstores:\n"
                            + body + "\nret\n.size stores,.-stores\n" + helper)
        run("gcc", "-nostdlib", "-no-pie", "-Wl,-e,stores", assembly, "-o", binary)

    proof = examples.parent / "words/proof.seal"
    link("mov %rsi,%rcx\nmov %edx,%eax\nrep stosb")
    fill = ("fn stores(p:ptr,n:u64,x:u8) region(p,n) modifies(p,0,n) "
            "ensures fill(p,x,n)")
    spec.write_text(fill)
    verify(binary, spec, proof)
    for wrong in (fill.replace("fill(p,x", "fill(p,0"), fill.replace("modifies(p,0,n)", "")):
        spec.write_text(wrong)
        verify(binary, spec, proof, "S402")
    zero = ("fn stores(p:ptr) region(p,16) modifies(p,0,16) "
            "ensures load64(p,0) == 0 and load64(p,8) == 0")
    spec.write_text(zero)
    for body in ("mov $16,%ecx\nxor %eax,%eax\nrep stosb", "pxor %xmm0,%xmm0\nmovups %xmm0,(%rdi)",
                 "pxor %xmm12,%xmm12\nmovdqu %xmm12,(%rdi)"):
        link(body)
        assert verify(binary, spec, proof)["nodes"] == 0
    spec.write_text(zero.replace("region(p,16)", "region(p,15)"))
    verify(binary, spec, proof, "S402")
    spec.write_text(zero)
    for body in ("movups %xmm0,(%rdi)", "pxor %xmm1,%xmm1\nmovups %xmm0,(%rdi)",
                 "pxor %xmm0,%xmm0\nmovaps %xmm0,(%rdi)"):
        link(body)
        verify(binary, spec, proof, "S503")
    link("xor %eax,%eax\npush %rax\nmov %rsp,%rsi\ncall publish\npop %rax",
         ".type publish,@function\npublish:\nmov %rsi,(%rdi)\nret\n.size publish,.-publish\n")
    spec.write_text("fn publish(out:ptr,local:ptr) region(out,8) region(local,8) "
                    "disjoint(out,local) modifies(out,0,8) ensures 1 "
                    "fn stores(out:ptr) region(out,8) modifies(out,0,8) ensures 1")
    assert verify(binary, spec, proof, "S503")["obligation"] == "escape"
    print("PASS  Seal symbolic REP, fixed fills, zero vectors and local borrow checks")


def certificate_tests(work, image, folder):
    def invoke(*args, expected=0):
        proc = subprocess.run([seal, *args, "--json"], capture_output=True, timeout=15)
        assert proc.returncode == expected, (args, proc)
        data = json.loads(proc.stdout)
        assert data["ok"] == (expected == 0) and data["mode"] == args[0], data
        if not expected:
            assert data["goals"][0]["proved"]
        return data

    def digest(data):
        return hashlib.sha256(data).digest()

    for name in ("through_local", "transfer_bytes", "accumulate"):
        spec = folder / f"{name}.spec.seal"
        cert = work / f"{name}.vc"
        report = invoke("prove", image, spec, "-o", cert)
        raw = cert.read_bytes()
        assert report["format"] == "SEALVC06" and report["certificate_bytes"] == len(raw)
        assert report["events"] > 0 and report["decoded_rules"] > 0 and report["local_lemmas"] >= 17
        for tag in (0x494e5354, 0x4348454b, 0x47415445, 0x4c454d4d):
            index = raw.index(tag.to_bytes(4, "little"), 104) + 4
            tampered = bytearray(raw[:-32])
            tampered[index] ^= 1
            invalid = work / "forged.vc"
            invalid.write_bytes(tampered + digest(tampered))
            invoke("check", image, spec, invalid, expected=1)
        assert raw[index] == 0
        for overlong in (b"\x80\x00", b"\xc0\x00\x00", b"\xff" + bytes(4)):
            forged = raw[:index] + overlong + raw[index + 1:-32]
            invalid.write_bytes(forged + digest(forged))
            invoke("check", image, spec, invalid, expected=1)
        assert raw[8:40] == digest(image.read_bytes()) and raw[40:72] == digest(spec.read_bytes())
        assert raw[72:104] == digest(report["model"].encode()) and raw[-32:] == digest(raw[:-32])
        checked = invoke("check", image, spec, cert)
        assert checked["manifest"] == report["manifest"] and checked["calls"] == report["calls"]
        assert checked["steps"] == report["steps"]
        if name == "transfer_bytes":
            assert report["calls"][0]["target"] == "transform"
    zero = work / "zero.spec.seal"
    zero.write_text("fn product(x:u64,y:u64) -> u64 runtime(libc) requires x == 0 ensures result == 0")
    small = work / "zero.vc"
    reduced = invoke("prove", image, zero, "-o", small)
    assert reduced["nodes"] == 0 and reduced["local_lemmas"] > 17
    invoke("check", image, zero, small)
    zero.write_text(zero.read_text().replace("runtime(libc)", ""))
    assert invoke("check", image, zero, small, expected=1)["code"] == "S507"
    zero.write_text(zero.read_text().replace("result == 0", "result == 1"))
    body = small.read_bytes()[:-32]
    body = body[:40] + digest(zero.read_bytes()) + body[72:]
    small.write_bytes(body + digest(body))
    invoke("check", image, zero, small, expected=1)
    assert report["nodes"] > 0
    other = work / "again.vc"
    invoke("prove", image, spec, examples.parent / "words/proof.seal", "-o", other)
    assert other.read_bytes() == raw
    invoke("prove", image, spec, "-o", other, expected=2)
    assert other.read_bytes() == raw
    changed = work / "changed-input"
    changed.write_bytes(image.read_bytes()[:-1] + bytes([image.read_bytes()[-1] ^ 1]))
    assert invoke("check", changed, spec, cert, expected=1)["code"] == "S507"
    changed.write_bytes(spec.read_bytes() + b" ")
    assert invoke("check", image, changed, cert, expected=1)["code"] == "S507"
    for i in (0, 40, 72, 104, len(raw) - 33, len(raw) - 1):
        changed.write_bytes(raw[:i] + bytes([raw[i] ^ 1]) + raw[i + 1:])
        assert invoke("check", image, spec, changed, expected=1)["code"] == "S507"
    for body in (raw[:104], raw[:-36], raw[:-32] + bytes(4), raw[:-36] + bytes([255]) * 4,
                 raw[:104] + bytes([255]) * 4 + raw[108:-32]):
        changed.write_bytes(body + digest(body))
        invoke("check", image, spec, changed, expected=1)
    invoke("check", image, spec, cert, "--module", proof, expected=2)
    bad = work / "wrong-rule.spec.seal"
    bad.write_text(spec.read_text().replace("* 31", "* 32"))
    failed = work / "failed.vc"
    invoke("prove", image, bad, "-o", failed, expected=1)
    assert not failed.exists()
    assert invoke("binary", image, spec)["symbol"] == "accumulate"
    print("PASS  Seal independent replay, exact input digests, altered and rehashed traces")


def exercise_portable(work):
    folder = examples.parent / "portable"
    src = folder / "portable.a"
    proof = examples.parent / "words/proof.seal"
    optimized, gcc = compile_both(work, src, ("-O2", "-fno-tree-loop-distribute-patterns"))
    obj, debug = work / "debug.o", work / "debug"
    run(compiler, "b", "-O0", "--hosted", "--emit-obj", src, obj)
    run("bash", root / "scripts/link_object.sh", obj, "-o", debug)
    for image in (debug, optimized, gcc):
        for name in ("wipe", "paired", "residue", "replace"):
            report = verify(image, folder / f"{name}.spec.seal", proof)
            entries = report["manifest"]
            assert all(member["blocks"] > 0 for member in entries)
            if name in ("wipe", "paired"):
                assert entries[0]["loops"] == 1
            if name == "replace":
                assert entries[0]["joins"] >= 1
            if name == "residue":
                assert [m["symbol"] for m in entries] == ["product", "quotient", "residue"]
        if image != gcc:
            report = verify(image, folder / "walk.spec.seal", proof)
            assert report["calls"][0]["target"] == "successor"
            assert report["manifest"][-1]["loops"] == 1

    def check(text, code=None, obligation=None):
        target = work / f"{text.split('fn ')[-1].split('(')[0]}.spec.seal"
        target.write_text(text)
        result = verify(optimized, target, proof, code)
        if obligation:
            assert result["obligation"] == obligation, result
        return result

    certificate_tests(work, optimized, folder)
    for name in ("transform", "accumulate"):
        verify(gcc, folder / f"{name}.spec.seal", proof)
    transform = (folder / "transform.spec.seal").read_text()
    fold = (folder / "accumulate.spec.seal").read_text()
    check(transform.replace("^ key", "^ 0"), "S402", "invariant_store")
    check(transform.replace("map(dst,src", "map(dst,dst"), "S503", "frame")
    check(transform.replace("modifies(dst,0,n)", ""), "S402", "frame")
    check(fold.replace("* 31", "* 32"), "S402", "fold_step")
    check(fold.replace("0,acc", "1,acc"), "S503", "invariant")
    check(fold.replace("variant n - i", "variant i"), "S402", "variant")
    check(fold.replace("ensures fold(buf,n,0,acc * 31", "ensures fold(buf,n,0,acc * 30"), "S402")
    transfer = (folder / "transfer_bytes.spec.seal").read_text()
    check(transfer.replace("n,byte)", "n,byte + 1)"), "S402", "ensures")
    check(transfer.replace("modifies(dst,0,n)\nensures", "modifies(dst,0,0)\nensures"), "S402")
    pair = (folder / "through_local.spec.seal").read_text().split("fn through_local")[0]
    check(pair.replace("p.high", "p.missing"), "S501")
    check(pair.replace("high:u64", "low:u64"), "S501")
    check(pair.replace("0x10", "0x10000000000000000"), "S501")
    check(pair.replace("0x10", "0xFG"), "S501")
    check(pair.replace("0x10", "0xF"), "S402")
    check(pair.replace("x + 1", "x + 2"), "S402")
    check("fn product(x:u64,y:u64) -> u64 requires x == 0x0 -- zero\n"
          "ensures x <= y and not (y < x) => result == 0 or y != y")
    check("fn product(x:u64,y:u64) -> u64 requires x == 0x0 "
          "ensures result + 2 * 3 == (0x01 | 2) ^ 5 and 14 / 3 == 4 and 14 % 3 == 2")
    check("fn product(x:u64,y:u64) -> u64 requires x == 0 "
          "ensures result == 0 and 0xffffffffffffffff & 7 == 7")
    wipe = (folder / "wipe.spec.seal").read_text()
    paired = (folder / "paired.spec.seal").read_text()
    check(wipe.replace("fill(ys,0,n)", "fill(ys,1,n)"), "S402", "invariant_store")
    check(wipe.replace("modifies(ys,0,n)", ""), "S402", "frame")
    check(wipe.replace("fill(ys,0,n)", "fill(xs,0,n)"), "S503", "invariant")
    check(wipe.replace("invariant i", "invariant n"), "S503", "invariant")
    check(wipe.replace("variant sub(n,i)", "variant i"), "S402", "variant")
    check(paired.replace("n,x,y)", "n,x,x)"), "S402")
    check("fn quotient(x:u64,y:u64) -> u64 ensures eq(result,result)", "S402", "division")
    check("fn residue(x:u64,y:u64) -> u64 requires eq(y,0) ensures 1", "S402", "division")
    check("fn product(x:u64,y:u64) -> u64 requires eq(x,0) ensures eq(result,0)")
    check("fn product(x:u64,y:u64) -> u64 requires eq(x,0) requires eq(x,1) ensures 1", "S505")
    prefix = "fn replace(cell:ptr,x:u64) -> u64 region(cell,8) modifies(cell,0,8) let(prev,load64(cell,0)) "
    fail = check(prefix + "requires eq(prev,18446744073709551615) ensures eq(result,0)", "S402", "ensures")
    assert {"name": "prev", "value": str(2**64 - 1)} in fail["counterexample"]
    branch = check(prefix + "requires eq(prev,0) requires eq(x,1) ensures eq(result,x)")
    assert branch["manifest"][0]["pruned"] > 0
    check(prefix + "requires eq(x,0) ensures eq(result,prev)")
    check(prefix + "requires prev <= 1024 requires x <= prev ensures result <= 1024")
    check(prefix + "requires prev <= 1024 requires x <= prev ensures result < 1024", "S402")
    check(prefix + "requires prev <= 0x8000000000000000 requires x <= prev "
          "ensures result < 0x8000000000000000", "S402")
    check(prefix + "ensures result == 0 ensures result == 0", "S402")
    check(prefix + "requires le(x,prev) ensures eq(result,prev)")
    check(prefix + "requires le(x,prev) ensures eq(result,x)", "S402", "ensures")
    check(prefix + "ensures le(prev,result) " * 65 + "ensures eq(prev,result)", "S402", "ensures")
    print("PASS  Seal portable cuts, loop calls, memory joins, wide arithmetic and sliced conditions")


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    exercise_functions(work)
    exercise_string_ops(work)
    exercise_portable(work)
    exercise_pairs(work)
    exercise_words(work)
    exercise_reads(work)
    exercise_buffers(work)
    exercise_branches(work)
    exercise_loops(work)
    exercise_transfers(work)
    for name, reference in programs.items():
        src = examples / f"{name}.a"
        spec = src.with_suffix(".spec.seal")
        native, hosted = compile_both(work, src)
        for image in (native, hosted):
            assert verify(image, spec)["inputs"] == 256
            if differential:
                observed = list(map(int, run(image).splitlines()))
                assert observed == [reference(x) for x in range(256)], image

    image = work / "flags"
    spec = examples / "flags.spec.seal"
    original = image.read_bytes()
    code = bytes.fromhex(verify(image, spec)["bytes"])
    assert original.count(code) == 1
    mutant = work / "mutant"
    index = code.index(bytes.fromhex("49 83 f2 15")) + 3
    changed = bytearray(code)
    changed[index] ^= 1
    mutant.write_bytes(original.replace(code, changed))
    err = verify(mutant, spec, error="S402")
    assert err["expected"] != err["actual"] and err["symbol"] == "flags", err
    for invalid in (b"\xcc" + code[1:], code[:-1] + b"\x90", b"\xc3" + code[1:]):
        mutant.write_bytes(original.replace(code, invalid))
        verify(mutant, spec, error="S503")
    for invalid in (b"", original[:63], original[:-1], original[:40] + b"\xff" * 8 + original[48:]):
        mutant.write_bytes(invalid)
        verify(mutant, spec, error="S502")
    verify(image, examples / "invert.spec.seal", error="S502")
    bad = work / "bad.spec.seal"
    for text in ("byte flags = x7", spec.read_text() + " zero", spec.read_text().replace("x5", "x8")):
        bad.write_text(text)
        verify(image, bad, error="S501")
    bad.write_text(spec.read_text().replace("one", "zero"))
    verify(image, bad, error="S402")
    attempt = work / "bad.seal"
    for text, error in [
        ("", "S406"),
        ("prove result by ?", "S400"),
        ("prove result by assume(machine = machine)", "S401"),
        ("prove result by refl(machine)", "S402"),
        ("goal result : machine = machine", "S403"),
        ("prove result by new_axiom(machine = machine)", "S403"),
    ]:
        attempt.write_text(text)
        verify(image, spec, attempt, error)


print("PASS  Seal binary proofs on native and C output and rejection cases",
      "(with differential tests)" if differential else "(symbolic only)")
