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
    reject("import missing", "H407")
    reject("import ../outside", "H002")
    reject("x: A import tactics", "H403")
    reject("import tactics lift := fn(x) x", "H102")
    path.write_text("import tactics x: A y: A theorem t : x = y by byReduction(x,y)")
    err = report("check", path, status=1)
    assert err["code"] == "H302" and err["file"] == "std/tactics.hull"
    assert err["trace"][-1]["file"] == str(path)
    path.write_text("import tactics import tactics x: A y: A theorem t : lam(x,x)(y) = y by byReduction(lam(x,x)(y),y)")
    assert report("check", path)["goals"][0]["proved"]
    assert report("goals", path, status=1)["code"] == "H403"
    path.write_text("""import tactics
x: A
y: A
f: A -> A
theorem applied : f(y) = f(y) by atArg(y)(refl(f))
theorem chained : f(y) = f(y) by chain(applied,applied,applied)
theorem two : lam(x,x)(lam(x,x)(y)) = y by thenConv(beta,beta)(lam(x,x)(lam(x,x)(y)),lam(x,x)(y))
""")
    assert len(report("check", path)["goals"]) == 3
    lib = path.with_name("shared.hull")
    other = path.with_name("project.hull")
    flags = ["--module", other, "--module", lib]
    lib.write_text("import tactics reduce := fn(a,b) byReduction(a,b)")
    other.write_text("import shared mapEq := fn(f,p) lift(f)(p)")
    path.write_text("import project import shared prove identity by reduce(lam(x,x)(y),y) prove mapped by mapEq(f,identity)")
    assert report("verify", spec, path, *flags)["goals"] == result["goals"]
    assert report("verify", spec, path, status=1)["code"] == "H407"
    assert report("verify", spec, path, *flags, "--module", lib, status=1)["code"] == "H102"
    assert report("goals", spec, *flags, status=2)["code"] == "H000"
    assert report("check", path, "--module", status=2)["code"] == "H000"
    assert report("check", path, "--module", path, status=1)["code"] == "H407"
    for source, code in [
        ("import project", "H407"),
        ("import shared", "H407"),
        ("import absent", "H407"),
        ("unsafe := fn(a) a", "H102"),
        ("forge := fn(a) admit(a)", "H403"),
        ("forge := fn(a) x", "H101"),
        ("a: A", "H403"),
        ("theorem forged : x = x by refl(x)", "H102"),
        ("prove identity by refl(x)", "H102"),
        ("identity := fn(t) refl(t)", "H102"),
        ("fake := refl(bool)", "H403"),
    ]:
        lib.write_text(source)
        err = report("verify", spec, path, *flags, status=1)
        assert err["code"] == code and err["file"] == str(lib), err
    path.write_text("import tactics import project")
    lib.write_text("reduce := fn(a,b) byReduction(a,b)")
    err = report("verify", spec, path, *flags, status=1)
    assert err["code"] == "H101" and err["file"] == str(lib)
    path.write_text("import project prove identity by reduce(lam(x,x)(y),y) prove mapped by mapEq(f,identity)")
    lib.write_text("import tactics reduce := fn(a,b) assume(a = b)")
    assert report("verify", spec, path, *flags, status=1)["code"] == "H401"
    lib.write_text("import tactics reduce := fn(a,b) trans(refl(a),refl(b))")
    err = report("verify", spec, path, *flags, status=1)
    assert err["code"] == "H302" and err["file"] == str(lib) and "reduce" in err["source"], err
    assert err["trace"][0]["file"] == str(path) and err["trace"][0]["call"] == "reduce"

print("PASS  Hull CLI and independent proof obligations")
