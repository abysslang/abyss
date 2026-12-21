import json
from pathlib import Path
import subprocess
import sys
import tempfile


binary = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1] / "pods/hull/examples"


def run(*args, status=0):
    proc = subprocess.run([binary, *args], capture_output=True, timeout=5)
    assert proc.returncode == status, (args, proc)
    return proc


def report(*args, status=0):
    proc = run(*args, "--json", status=status)
    assert not proc.stderr, proc.stderr
    value = json.loads(proc.stdout)
    assert value["ok"] == (status == 0)
    return value


spec = examples / "spec.hull"
proof = examples / "proof.hull"
assert b"inst_type" in run("rules").stdout
assert report("check", examples / "identity.hull")["mode"] == "check"
goals = report("goals", spec)["goals"]
assert [g["name"] for g in goals] == ["identity", "mapped"]
assert not any(g["proved"] for g in goals)
result = report("verify", spec, proof)
assert result["goals"] == [dict(g, proved=True) for g in goals]
assert report("verify", spec, status=2)["code"] == "H000"

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'quote"here.hull'
    assert report("verify", spec, path, status=2)["code"] == "H011"

    def reject(source, code, separate=False):
        path.write_bytes(source.encode())
        cmd = ("verify", spec, path) if separate else ("check", path)
        error = report(*cmd, status=1)
        assert error["file"] == str(path) and error["code"] == code, error
        assert error["hint"] and error["message"], error
        return error

    source = "x: bool\r\ny: bool\r\nbad := fn(p) trans(p, refl(y))\r\ntheorem demo : x = y by bad(refl(x))"
    err = reject(source, "H302")
    assert (err["goal"], err["expected"], err["actual"]) == ("demo", "x:bool", "y:bool")
    assert (err["line"], err["column"], err["length"]) == (3, 14, 5)
    assert err["offset"] == source.index("trans")
    assert err["trace"][0]["call"] == "bad" and err["trace"][0]["line"] == 4
    proc = run("check", path, status=1)
    assert not proc.stdout and b"^" in proc.stderr and b"called" in proc.stderr
    err = reject("x: A theorem t : x = x by refll(x)", "H101")
    assert "'refl'" in err["hint"]
    assert "refl(x)" in reject("x: A theorem t : x = x by ?", "H400")["hint"]
    assert "beta" in reject("prove identity by ?", "H400", True)["hint"]
    err = reject("prove identity by beta(lam(x,x)(y))", "H406", True)
    assert err["goal"] == "mapped"
    reject("prove identity by assume(lam(x,x)(y) = y)", "H401", True)
    reject("prove identity by new_axiom(lam(x,x)(y) = y)", "H403", True)
    reject("goal identity : x = x", "H403", True)
    reject("prove identity by refl(x)", "H402", True)
    reject("prove identity by identity", "H101", True)
    reject(proof.read_text() + "\x00", "H002", True)
    reject("x: A theorem t : x = x by " + "(" * 5000 + "refl(x)" + ")" * 5000, "H010")
    reject("f := fn(g) g(g) p := f(f)", "H010")
    reject("a" * 65537, "H010")
    reject("", "H405")

print("PASS  Hull CLI and independent proof obligations")
