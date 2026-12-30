import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
compiler, seal, sonar = (Path(arg).resolve() for arg in sys.argv[1:])
env = dict(os.environ, ABYSS_DEV=str(root), ABYSS_COMPILER=str(compiler), ABYSS_SEAL=str(seal))


def run(*args, cwd=None, reject=False):
    proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=30)
    assert proc.returncode == int(reject), (args, proc.stdout[:800], proc.stderr[-800:])
    return proc.stdout


def replay(image, spec, work):
    cert = work / (image.name + spec.stem + ".vc")
    issued = json.loads(run(seal, "prove", image, spec, "-o", cert, "--json"))
    checked = json.loads(run(seal, "check", image, spec, cert, "--json"))
    for key in ("manifest", "calls", "local_lemmas", "events", "decoded_rules", "checked_updates"):
        assert issued[key] == checked[key]
    assert checked["goals"][0]["proved"] and checked["decoded_rules"]
    return checked


def slabwal(work):
    folder = root / "pods/seal/examples/slabwal"
    source = folder / "slabwal.a"
    native = work / "native"
    obj = work / "native.o"
    run(compiler, "b", "-O2", "--hosted", "--emit-obj", source, obj)
    run("bash", root / "scripts/link_object.sh", obj, "-o", native)
    specs = sorted(folder.glob("*.spec.seal"))
    assert len(specs) == 11
    for spec in specs:
        result = replay(native, spec, work)
        if spec.name == "wal_apply_put.spec.seal":
            assert result["checked_updates"] > 0
            targets = {c["target"] for c in result["calls"] if c["kind"] == "summary"}
            assert targets == {"wal_crc", "wal_verify_record", "slab_put"}, targets
    bundle = work / "wal"
    contracts = bundle / "seal/specs"
    contracts.mkdir(parents=True)
    for spec in specs:
        name = spec.name.split(".")[0]
        source_text = spec.read_text()
        body = source_text[source_text.index("fn " + name + "("):]
        types = [line for line in source_text.splitlines() if line.startswith("layout ")]
        (contracts / spec.name).write_text("\n".join(types + [body]))
    mask = (folder / "wal_copy_page.spec.seal").read_text().split("fn wal_copy_page")[0]
    (contracts / "wal_mask_page.spec.seal").write_text(mask)
    for mode in ("prove", "check"):
        data = json.loads(run(seal, "bundle", mode, native, "--json", cwd=bundle))
        assert data["ok"] and len(data["functions"]) == 13 and data["memory_safety"]
    mixed = contracts / "wal_apply_put.spec.seal"
    mixed.write_text(mixed.read_text().replace("gen: u64", "gen: u32"))
    data = json.loads(run(seal, "bundle", "check", native, "--json", cwd=bundle, reject=True))
    assert "conflicting layout Slab" in data["error"]
    forward = work / "forward.spec.seal"
    crc = (folder / "wal_crc.spec.seal").read_text()
    forward.write_text(crc + "fn forward_crc(buf:ptr,n:u64) -> u64 region(buf,n) "
                       "ensures fold(buf,n,0,acc * 31 + byte)")
    assert replay(native, forward, work)["calls"][0]["target"] == "wal_crc"
    bad = work / "bad.spec.seal"
    for name, old, new in (("wal_commit_put", " * 31", " * 32"),
                           ("slab_alloc", "modifies(used,0,cap)", ""),
                           ("slab_init", "fill(used,0,cap)", "fill(used,1,cap)")):
        text = (folder / f"{name}.spec.seal").read_text()
        offset = text.rindex(old)
        bad.write_text(text[:offset] + new + text[offset + len(old):])
        raw = run(seal, "prove", native, bad, "-o", work / "bad.vc", "--json", reject=True)
        assert not json.loads(raw)["ok"] and not (work / "bad.vc").exists()
    src, gcc = work / "native.c", work / "gcc"
    run(compiler, "b", "-O2", source, src)
    run("gcc", "-O2", "-fcf-protection=none", "-no-pie", src, "-o", gcc, "-lm", "-pthread")
    replay(gcc, folder / "wal_copy_page.spec.seal", work)
    print("PASS  Seal replayed eleven slab and WAL manifests and one bundle, rejected conflicting layouts, frames and folds")


def imports(work):
    folder = work / "linked"
    specs = folder / "seal/specs"
    specs.mkdir(parents=True)
    source = folder / "calls.S"
    source.write_text(""".text
.globl main
.type main,@function
main:
    xor %eax,%eax
    ret
.size main,.-main
.globl acquire
.type acquire,@function
acquire:
    push %rbp
    call malloc@PLT
    pop %rbp
    ret
.size acquire,.-acquire
.globl cycle
.type cycle,@function
cycle:
    call cycle
    ret
.size cycle,.-cycle
.section .note.GNU-stack,"",@progbits
""")
    image = folder / "calls"
    run("gcc", "-no-pie", source, "-o", image)

    def bundle(mode, symbol, reject=False):
        return json.loads(run(seal, "bundle", mode, image, "--entry", symbol, "--json",
                              cwd=folder, reject=reject))

    spec = specs / "acquire.spec.seal"
    spec.write_text("fn acquire(n:u64) ensures 1")
    assert "runtime(libc)" in bundle("prove", "acquire", True)["error"]
    spec.write_text("fn acquire(n:u64) runtime(libc) ensures 1")
    bundle("prove", "acquire")
    data = bundle("check", "acquire")
    first, last = data["functions"]
    assert first["symbol"] == "malloc" and first["status"] == "assumed"
    assert last["callees"] == ["malloc"] and last["assumptions"] == ["runtime(libc)"]
    (specs / "cycle.spec.seal").write_text("fn cycle() ensures 1")
    assert "recursive" in bundle("prove", "cycle", True)["error"]
    bundle("check", "acquire")
    print("PASS  Seal standalone closure requires explicit imports and rejects recursion")


def package(work):
    app = work / "app"
    dep = work / "arithmetic"
    specs = app / "seal/specs"
    proofs = app / "seal/proofs"
    library = dep / "seal/specs"
    for folder in (specs, proofs, library):
        folder.mkdir(parents=True)
    (app / "pod.json").write_text(json.dumps({
        "name": "consumer", "entry": "main.a",
        "dependencies": {"arithmetic": {"path": "../arithmetic"}},
    }))
    (dep / "pod.json").write_text('{"name":"arithmetic","entry":"math.a"}')
    leaf = dep / "math.a"
    code = "bump :: extern fn(x u64) u64 { x + 1 }\n"
    leaf.write_text(code)
    (app / "main.a").write_text("""mem :: import("std").mem
math :: import("arithmetic")
clear :: extern fn(d &u8, n u64) { mem.mem_zero(d,n) }
duplicate :: extern fn(d, s &u8, n u64) { mem.mem_copy(d,s,n) }
wrap :: extern fn(x u64) u64 { math.bump(x) }
same_byte :: extern fn(p, q &u8) u8 { q[0] }
shared :: extern fn(p &u8) u8 { same_byte(p,p) }
main :: fn() { x: [8]u8, clear(&x[0],8) }
""")
    (specs / "clear.spec.seal").write_text(
        "fn clear(d:ptr,n:u64) region(d,n) modifies(d,0,n) ensures fill(d,0,n)")
    (specs / "duplicate.spec.seal").write_text(
        "fn duplicate(d:ptr,s:ptr,n:u64) region(d,n) region(s,n) disjoint(d,s) "
        "readonly(s) modifies(d,0,n) ensures map(d,s,n,byte)")
    (specs / "wrap.spec.seal").write_text("fn wrap(x:u64) -> u64 ensures result == x + 1")
    (specs / "shared.spec.seal").write_text(
        "fn shared(p:ptr) -> u8 region(p,1) readonly(p) ensures result == load8(p,0)")
    same = specs / "same_byte.spec.seal"
    alias = "fn same_byte(p:ptr,q:ptr) -> u8 region(p,1) alias(q,p) readonly(p) ensures result == load8(p,0)"
    same.write_text(alias)
    contract = library / "bump.spec.seal"
    contract.write_text("fn bump(x:u64) -> u64 ensures result == x + 1")
    script = proofs / "wrap.seal"
    script.write_text("prove result by bdd(machine)\n")
    lock = app / "seal/seal.lock"

    def action(mode, *args, reject=False):
        data = json.loads(run(sonar, "seal", mode, "-O0", "--json", *args, cwd=app, reject=reject))
        assert data["ok"] != reject and data["mode"] == mode, data
        assert data["replayed"] == (mode == "check" and not reject)
        return data

    def rows(data):
        return {v["symbol"]: v for v in data["functions"]}

    assert rows(action("status", reject=True))["clear"]["status"] == "unproved"
    result = action("prove")
    original = lock.read_bytes()
    doc = json.loads(original)
    table = rows(doc)
    assert result["memory_safety"] and table["main"]["provider"] == "seal"
    assert table["clear"]["callees"] == ["mem_zero"]
    assert table["mem_zero"]["callees"] == ["mem_set"]
    assert table["duplicate"]["callees"] == ["mem_copy"]
    assert table["mem_copy"]["provider"] == "std"
    assert table["bump"]["provider"] == "arithmetic" and table["wrap"]["callees"] == ["bump"]
    assert table["bump"]["spec_sha256"] == hashlib.sha256(contract.read_bytes()).hexdigest()
    assert table["wrap"]["proof_sha256"] == hashlib.sha256(script.read_bytes()).hexdigest()
    cache = app / result["certificate"]
    raw = cache.read_bytes()
    assert doc["cert_digest"] == hashlib.sha256(raw).hexdigest()
    action("check")
    action("status")
    action("prove")
    assert lock.read_bytes() == original and cache.read_bytes() == raw
    leaf.write_text(code.replace("+ 1", "+ 2"))
    wrong = rows(action("check", reject=True))
    for name in ("bump", "wrap"):
        assert wrong[name]["status"] == "stale" and wrong[name]["resolved_spec_path"].endswith(name + ".spec.seal")
    assert wrong["mem_set"]["status"] == "proved" and wrong["wrap"]["stale_callees"] == ["bump"]
    failed = action("prove", reject=True)
    assert failed["obligation"] == "ensures" and failed["pc"] > 0
    assert failed["counterexample"][0]["name"] == "x"
    assert lock.read_bytes() == original
    leaf.write_text(code)
    action("check")
    script.write_text("invalid")
    assert rows(action("status", reject=True))["wrap"]["status"] == "stale"
    action("prove", reject=True)
    script.write_text("prove result by bdd(machine)\n")
    same.write_text(alias.replace("readonly(p)", "readonly(p) modifies(q,0,1)"))
    assert "permission" in action("prove", reject=True)["error"]
    same.write_text(alias.replace("alias(q,p)", "alias(q,p) alias(q,p)"))
    action("prove", reject=True)
    same.write_text(alias.replace("alias(q,p)", "region(q,1) disjoint(p,q)"))
    action("prove", reject=True)
    same.write_text(alias)
    saved = contract.read_text()
    contract.unlink()
    assert rows(action("check", reject=True))["bump"]["issue"] == "missing contract"
    contract.write_text(saved)
    extra = specs / "bump.spec.seal"
    extra.write_text(saved)
    assert "ambiguous" in action("check", reject=True)["error"]
    extra.unlink()
    lock.write_bytes(original + b" ")
    action("check", reject=True)
    lock.write_bytes(original)
    corrupted = bytearray(raw[:-32])
    corrupted[104] ^= 1
    forged = bytes(corrupted) + hashlib.sha256(corrupted).digest()
    cache.write_bytes(forged)
    action("check", reject=True)
    lock.write_bytes(original.replace(doc["cert_digest"].encode(), hashlib.sha256(forged).hexdigest().encode()))
    action("status")
    action("check", reject=True)
    cache.write_bytes(raw)
    lock.write_bytes(original)
    action("check")
    assert set(rows(action("prove", "--entry", "clear"))) == {"clear", "mem_zero", "mem_set"}
    action("check", "--entry", "clear")
    action("check", reject=True)
    print("PASS  Sonar Seal library discovery, alias permissions, direct closure, stale dependents and forged locks")


with tempfile.TemporaryDirectory() as work:
    imports(Path(work))
    package(Path(work))
    slabwal(Path(work))
