import json
from pathlib import Path
import subprocess
import sys
import tempfile


compiler, hull = (Path(arg).resolve() for arg in sys.argv[1:])
root = Path(__file__).resolve().parents[1]
examples = root / "pods/hull/examples/bytes"
proof = examples / "proof.hull"
programs = {
    "invert": lambda x: 255 - x,
    "scale": lambda x: (8 * x) % 256,
    "flags": lambda x: 128 + ((x % 64) ^ 21),
}


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, timeout=30).stdout


def verify(image, spec, script=proof, error=None):
    cmd = [hull, "binary", image, spec, script, "--json"]
    proc = subprocess.run(cmd, capture_output=True, timeout=5)
    assert proc.returncode == (1 if error else 0), (cmd, proc)
    reply = json.loads(proc.stdout)
    assert reply["mode"] == "binary" and reply["ok"] == (error is None), reply
    if error:
        assert reply["code"] == error and reply["hint"], reply
    else:
        assert reply["symbol"] == spec.stem and reply["address"] > 0, reply
        assert reply["contract"] == spec.read_text().strip()
        goal, = reply["goals"]
        assert goal["name"] == "result" and goal["proved"], reply
        assert bytes.fromhex(reply["bytes"]) in image.read_bytes(), reply
    return reply


def compile_both(work, src):
    name = src.stem
    obj, c = work / "out.o", work / "out.c"
    native, hosted = work / name, work / f"{name}-gcc"
    run(compiler, "b", "-O2", "--emit-obj", "--hosted", src, obj)
    run("bash", root / "scripts/link_object.sh", obj, "-o", native)
    run(compiler, "b", "-O2", src, c)
    run("gcc", "-O2", "-fcf-protection=none", "-no-pie", c, "-o", hosted)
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
    assert set(operations) == {spec.stem for spec in pairs.glob("*.spec")}
    expected = bytes(op(x, y) for x in range(256) for y in range(256) for op in operations.values())
    native, hosted = compile_both(work, pairs / "arithmetic.a")
    for image in (native, hosted):
        assert run(image) == expected, image
        for name in operations:
            result = verify(image, pairs / f"{name}.spec")
            assert result["inputs"] == 65536 and result["input_bits"] == 16 and result["width"] == 8
            assert result["method"] == "bdd" and result["steps"] > 0 and result["nodes"] > 0
            assert "counterexample" not in result, result

    spec = work / "wrong.spec"
    for text, code in [
        ("pair add8 = add(x)", "H001"),
        ("pair add8 = add(x, z)", "H501"),
        ("pair add8 = add(x, y) extra", "H501"),
        ("pair add8 = " + "add(x," * 12 + "y" + ")" * 12, "H010"),
        ("byte add8 = x7 x6 x5 x4 x3 x2 x1 x0", "H503"),
    ]:
        spec.write_text(text)
        verify(native, spec, error=code)
    spec.write_text("pair sat_add = add(x, y)")
    for image in (native, hosted):
        err = verify(image, spec, error="H402")
        assert err["counterexample"] == {"x": 1, "y": 255, "expected": 0, "actual": 255}, err

    for text, witness in [
        ("pair min8 = select(eq(and(x,y),full),zero,select(lt(x,y),x,y))", (255, 255, 0, 255)),
        ("pair sub8 = sub(y,x)", (0, 1, 1, 255)),
        ("pair less8 = slt(x,y)", (0, 128, 0, 1)),
    ]:
        spec.write_text(text)
        err = verify(native, spec, error="H402")
        assert err["counterexample"] == dict(zip(("x", "y", "expected", "actual"), witness)), err
    equivalent = work / "add8.spec"
    equivalent.write_text("pair add8 = select(or(x,y),add(x,y),sub(one,one))")
    verify(native, equivalent)

    bad_proof = work / "incomplete.hull"
    bad_proof.write_text("prove result by refl(machine)")
    err = verify(native, pairs / "min8.spec", bad_proof, error="H201")
    assert "counterexample" not in err
    original = native.read_bytes()
    spec = pairs / "min8.spec"
    code = bytes.fromhex(verify(native, spec)["bytes"])
    pos = code.index(bytes.fromhex("0f 83"))
    assert original.count(code) == 1
    mutant = work / "mutated-branch"
    for jump in ("0f 82", "0f 83 ff ff ff ff", "0f 83 01 00 00 00", "0f 83 7f 00 00 00", "0f 8a"):
        edit = bytes.fromhex(jump)
        changed = code[:pos] + edit + code[pos + len(edit):]
        mutant.write_bytes(original.replace(code, changed))
        err = verify(mutant, spec, error="H402" if jump == "0f 82" else "H503")
        if jump == "0f 82":
            assert err["counterexample"] == {"x": 0, "y": 1, "expected": 0, "actual": 1}, err
    print("PASS  Hull pair proofs on both backends, 14 functions, all 65536 pairs per function")


words = examples.parent / "words"
word_proof = words / "proof.hull"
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
    spec = work / "add64.spec"
    for image in images:
        for path in sorted(specs.glob("*.spec")):
            reply = verify(image, path, word_proof)
            sample = reply["admitted"]
            x, y = sample["x"], sample["y"]
            assert (y < x if path.stem == "sub16" else x + y <= maximum)
        spec.write_text("pair u64 add64 requires and(eq(x,full),eq(y,one)) ensures eq(result,zero)")
        assert verify(image, spec, word_proof)["admitted"] == {"x": maximum, "y": 1}
        spec.write_text("pair u64 add64 requires eq(x,full) ensures eq(result,x)")
        witness = verify(image, spec, word_proof, "H402")["counterexample"]
        assert witness == {"x": maximum, "y": 1, "expected": 1, "actual": 0, "result": 0}
        spec.write_text("pair u64 add64 requires eq(x,full) = x")
        witness = verify(image, spec, word_proof, "H402")["counterexample"]
        assert witness == {"x": maximum, "y": 1, "expected": maximum, "actual": 0}

    for clause, code in [
        ("requires lt(x,x) = x", "H505"),
        ("requires and(lt(x,y),lt(y,x)) ensures eq(result,x)", "H505"),
        ("requires zero ensures eq(result,zero)", "H505"),
        ("requires x = x", "H501"),
        ("requires eq(result,x) = x", "H501"),
        ("ensures add(result,x)", "H501"),
        ("ensures eq(x,x)", "H501"),
        ("= result", "H501"),
        ("ensures eq(result,x) requires zero", "H501"),
    ]:
        spec.write_text("pair u64 add64 " + clause)
        verify(images[0], spec, word_proof, code)
    print("PASS  Hull guarded word contracts, nonempty domains and replayed failures")


def exercise_words(work):
    assert set(word_ops) == {spec.stem for spec in words.glob("*.spec")}
    expected = []
    for x in values:
        for y in values:
            for name, op in word_ops.items():
                mask = 2**int(name[-2:]) - 1
                expected.append(op(x & mask, y & mask) & mask)

    native, hosted = compile_both(work, words / "words.a")
    for image in (native, hosted):
        assert list(map(int, run(image).splitlines())) == expected, image
        for name in word_ops:
            report = verify(image, words / f"{name}.spec", word_proof)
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
    spec = work / "wrong.spec"
    for text, witness in [
        ("pair u64 high64 = 0", (2**63, 0, 0, 1)),
        ("pair u64 wide64 = 18446744073709551615", (0, 0, maximum, 2**32)),
        ("pair u64 sat64 = add(x,y)", (1, maximum, 0, maximum)),
        ("pair u64 add64 = select(eq(and(x,y),full),zero,add(x,y))", (maximum, maximum, 0, maximum - 1)),
    ]:
        spec.write_text(text)
        error = verify(native, spec, word_proof, error="H402")
        assert error["counterexample"] == dict(zip(("x", "y", "expected", "actual"), witness)), error

    for text, code in [
        ("pair u128 add64 = add(x,y)", "H501"),
        ("pair u16 high64 = zero", "H503"),
        ("pair u16 add16 = 65536", "H501"),
        ("pair u64 add64 = 18446744073709551616", "H501"),
        ("pair u64 add64 = 12 34", "H501"),
        ("pair u64 add64 = " + "add(" * 11 + "x" + ",y)" * 11, "H010"),
    ]:
        spec.write_text(text)
        verify(native, spec, word_proof, error=code)

    spec = words / "add64.spec"
    script = work / "conversion.hull"
    script.write_text("solve := fn(circuit) bdd(circuit) prove result by solve(machine)")
    result = verify(native, spec, script)
    for text, code in [
        ("prove result by machine", "H201"),
        ("prove result by bdd(bdd(machine))", "H201"),
        ("prove result by bdd(machine) prove result by bdd(machine)", "H102"),
        ("prove result by ?", "H400"),
        ("prove result by new_axiom(machine)", "H403"),
        ("prove result by bdd(machine) goal fake : machine", "H403"),
    ]:
        script.write_text(text)
        verify(native, spec, script, error=code)

    original = native.read_bytes()
    code = bytes.fromhex(result["bytes"])
    opcode = bytes.fromhex("4d 03 d0")
    assert original.count(code) == 1 and code.count(opcode) == 1
    mutant = work / "truncated"
    mutant.write_bytes(original.replace(code, code.replace(opcode, bytes.fromhex("45 03 d0"))))
    failure = verify(mutant, spec, word_proof, error="H402")
    example = failure["counterexample"]
    assert example["expected"] == (example["x"] + example["y"]) & maximum
    assert example["actual"] == example["expected"] & 0xFFFFFFFF
    assert example["expected"] > 0xFFFFFFFF
    spec = words / "wide64.spec"
    code = bytes.fromhex(verify(native, spec, word_proof)["bytes"])
    wide = (2**32).to_bytes(8, "little")
    assert code.count(wide) == 1 and original.count(code) == 1
    mutant.write_bytes(original.replace(code, code.replace(wide, bytes(8))))
    failure = verify(mutant, spec, word_proof, error="H402")
    assert failure["counterexample"] == {"x": 0, "y": 0, "expected": 2**32, "actual": 0}
    print("PASS  Hull symbolic u16/u32/u64 proofs on both backends, 17 functions and wide counterexamples")


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    exercise_pairs(work)
    exercise_words(work)
    for name, reference in programs.items():
        src = examples / f"{name}.a"
        spec = src.with_suffix(".spec")
        native, hosted = compile_both(work, src)
        for image in (native, hosted):
            assert verify(image, spec)["inputs"] == 256
            observed = list(map(int, run(image).splitlines()))
            assert observed == [reference(x) for x in range(256)], image

    image = work / "flags"
    spec = examples / "flags.spec"
    original = image.read_bytes()
    code = bytes.fromhex(verify(image, spec)["bytes"])
    assert original.count(code) == 1
    mutant = work / "mutant"
    index = code.index(bytes.fromhex("49 83 f2 15")) + 3
    changed = bytearray(code)
    changed[index] ^= 1
    mutant.write_bytes(original.replace(code, changed))
    err = verify(mutant, spec, error="H402")
    assert err["expected"] != err["actual"] and err["symbol"] == "flags", err
    for invalid in (b"\xcc" + code[1:], code[:-1] + b"\x90", b"\xc3" + code[1:]):
        mutant.write_bytes(original.replace(code, invalid))
        verify(mutant, spec, error="H503")
    for invalid in (b"", original[:63], original[:-1], original[:40] + b"\xff" * 8 + original[48:]):
        mutant.write_bytes(invalid)
        verify(mutant, spec, error="H502")
    verify(image, examples / "invert.spec", error="H502")
    bad = work / "bad.spec"
    for text in ("byte flags = x7", spec.read_text() + " zero", spec.read_text().replace("x5", "x8")):
        bad.write_text(text)
        verify(image, bad, error="H501")
    bad.write_text(spec.read_text().replace("one", "zero"))
    verify(image, bad, error="H402")
    attempt = work / "bad.hull"
    for text, error in [
        ("", "H406"),
        ("prove result by ?", "H400"),
        ("prove result by assume(machine = machine)", "H401"),
        ("prove result by refl(machine)", "H402"),
        ("goal result : machine = machine", "H403"),
        ("prove result by new_axiom(machine = machine)", "H403"),
    ]:
        attempt.write_text(text)
        verify(image, spec, attempt, error)


print("PASS  Hull binary proofs on native and C output, exhaustive byte checks and rejection cases")
