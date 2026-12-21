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
        goal, = reply["goals"]
        assert goal["name"] == "result" and goal["proved"], reply
        assert bytes.fromhex(reply["bytes"]) in image.read_bytes(), reply
    return reply


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    for name, reference in programs.items():
        src = examples / f"{name}.a"
        spec = src.with_suffix(".spec")
        obj, c = work / "out.o", work / "out.c"
        native, hosted = work / name, work / f"{name}-gcc"
        run(compiler, "b", "-O2", "--emit-obj", "--hosted", src, obj)
        run("bash", root / "scripts/link_object.sh", obj, "-o", native)
        run(compiler, "b", "-O2", src, c)
        run("gcc", "-O2", "-fcf-protection=none", "-no-pie", c, "-o", hosted)
        for image in (native, hosted):
            verify(image, spec)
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
