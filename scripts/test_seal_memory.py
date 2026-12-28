import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
grove = root / "pods/seal/examples/grove"
compiler, seal, sonar = (Path(arg).resolve() for arg in sys.argv[1:])
env = dict(os.environ, ABYSS_DEV=str(root), ABYSS_COMPILER=str(compiler), ABYSS_SEAL=str(seal))


def run(work, *args, reject=False):
    p = subprocess.run(args, cwd=work, env=env, capture_output=True, timeout=30)
    assert p.returncode == int(reject), (args, p.returncode, p.stdout[-700:], p.stderr[-700:])
    return p.stdout


def report(work, *args, reject=False):
    d = json.loads(run(work, *args, "--json", reject=reject))
    assert d["ok"] != reject, d
    if reject:
        assert not d.get("end_to_end"), d
    return d


def native(work, source, level="-O2"):
    src = work / "main.a"
    src.write_text(source)
    run(work, compiler, "b", level, "--hosted", "--emit-obj", src, "test.o")
    run(work, "bash", root / "scripts/link_object.sh", "test.o", "-o", "test")
    return work / "test"


def machine(work):
    def assemble(body, more=""):
        text = f".text\n.globl main\n.type main,@function\nmain:\n{body}\n.size main,.-main\n{more}\n"
        (work / "fixture.S").write_text(text)
        run(work, "gcc", "-no-pie", "fixture.S", "-o", "fixture")
        return work / "fixture"

    def probe(body, expected, more=""):
        image = assemble(body, more)
        d = report(work, seal, "bundle", "prove", image, "--memory", reject=True)
        assert d["code"] == "S610" and d["obligation"] == expected, (body, d)
        assert d["pc"] and d["symbol"] and d["hint"] and d["call_stack"][0] == "main"
        if expected == "trap":
            assert d["branch_choices"] == [True]
        if expected == "bounds":
            assert d["last_access"]["mode"] == "write"

    image = assemble("test %edi,%edi\nje 1f\nmov $7,%eax\nret\n1: xor %eax,%eax\nret")
    for mode in ("prove", "status", "check"):
        d = report(work, seal, "bundle", mode, image, "--memory")
        assert d["paths"] == 2 and d["end_to_end"] == (mode == "check"), d
        assert not d["object_safety"] and not d["heap_checked"]
    empty = report(work, seal, "bundle", "prove", image, "--heap", reject=True)
    assert empty["obligation"] == "coverage"
    probe("test %edi,%edi\nje 1f\nret\n1: ud2", "trap")
    probe("movq $1,(%rsp)\nret", "bounds")
    probe("sub $8,%rsp\nmovw $3,7(%rsp)\nadd $8,%rsp\nret", "bounds")
    probe("sub $8,%rsp\nmovl $2,(%rsp)\nmovq (%rsp),%rax\nadd $8,%rsp\nret", "initialization")
    probe("mov (%rdi),%rax\nret", "provenance")
    probe("xor %ebx,%ebx\nret", "abi_saved")
    probe("std\nret", "abi_return")
    probe("call main\nret", "abi_call")
    probe("sub $8,%rsp\ncall main\nadd $8,%rsp\nret", "stack_depth")
    probe("sub $8,%rsp\ncall leaf\nmov (%rax),%rax\nadd $8,%rsp\nret", "lifetime",
          ".type leaf,@function\nleaf: push %rbp\nmov %rsp,%rax\npop %rbp\nret\n.size leaf,.-leaf")
    probe("lea item(%rip),%rax\nmovq $2,(%rax)\nret", "bounds",
          ".data\n.type item,@object\nitem: .long 1\n.size item,.-item")
    probe("mov $0,%edx\nmov $0,%ecx\ndivq %rcx\nret", "division")
    probe("jmp *%rax", "decode")
    probe("1: jmp 1b", "budget")
    image = assemble("ret", ".globl partial\n.type partial,@function\npartial: ret\n.size partial,.-partial")
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--memory", "--entry", "partial")
        assert not d["end_to_end"] and d["scope"] == "function_to_return"
    print("PASS  Closed memory explores unknown branches and enforces frame, ABI and lifetime rules")


def graphs(work):
    image = native(work, (grove / "graphs.a").read_text())
    for count in range(64):
        run(work, image, *(["item"] * count))
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--heap")
        assert d["paths"] == d["collections"] == 64
        assert d["survivors"] == 80 and d["reclaimed"] == 48
        assert d["graph_slots"] == 128 and d["graph_edges"] == 144
        assert d["allocations"] == 176
    print("PASS  All directed graphs and root subsets over two managed objects")


def families(work):
    image = native(work, (grove / "main.a").read_text(), "-O0")
    src = (grove / "vector.spec.seal").read_text()
    specs = work / "seal/specs"
    specs.mkdir(parents=True, exist_ok=True)
    spec = specs / "is_empty.spec.seal"
    spec.write_text(src)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image)
        assert len({f["address"] for f in d["functions"][0]["instances"]}) == 2
        assert not d["end_to_end"]
        d = report(work, seal, "bundle", mode, image, "--heap")
        assert d["paths"] == 2 and d["collections"] == 8 and d["heap_checked"] == (mode == "check")
    spec.write_text(src.replace(" instances", ""))
    report(work, seal, "bundle", "prove", image, reject=True)
    spec.write_text(src)
    a = ".text\n.type is_empty,@function\nis_empty: cmpq $0,8(%rdi)\nsete %al\nret\n.size is_empty,.-is_empty\n"
    b = ".text\n.type is_empty,@function\nis_empty: xor %eax,%eax\nret\n.size is_empty,.-is_empty\n"
    (work / "one.S").write_text(a + ".globl main\nmain: ret\n")
    (work / "two.S").write_text(b)
    run(work, "gcc", "-no-pie", "one.S", "two.S", "-o", "mixed")
    bad = report(work, seal, "bundle", "prove", work / "mixed", reject=True)
    assert "witness" in bad["error"].lower() or "ensures" in bad["error"], bad
    for level in ("-O1", "-O3"):
        image = native(work, (grove / "main.a").read_text(), level)
        for mode in ("prove", "check"):
            d = report(work, seal, "bundle", mode, image, "--heap")
            assert d["paths"] == 2 and d["reclaimed"] == 12
    print("PASS  One contract checks all linked vector instances and rejects a bad second body")


def defaults(work):
    manifest = work / "pod.json"
    manifest.write_text('{"name":"tiny","entry":"main.a"}')
    (work / "main.a").write_text("main :: fn() {}")
    for mode in ("prove", "check"):
        doc = report(work, sonar, "seal", mode)
        assert doc["profile"] == "memory" and doc["end_to_end"] == (mode == "check")
    manifest.write_text('{"name":"tiny","entry":"main.a","seal":"heap"}')
    d = report(work, sonar, "seal", "prove", "--memory", reject=True)
    assert d["obligation"] == "coverage" and d["profile"] == "heap"
    print("PASS  Sonar uses memory in a fresh pod and preserves the heap policy")


def dynamic(work):
    image = native(work, """Node :: struct { next &Node, value u64 }
main :: fn() {
    h := GC.new()
    x := h.create(Node)
    x.next = x
    x.value = 42
    _ := h.collect()
    if x.value != 42 { @trap() }
    h.destroy()
}
""")
    for mode in ("prove", "check"):
        marker = report(work, seal, "bundle", mode, image, "--entry", "gc_mark_once",
                        "--library", "std", root / "pods/std/seal")
        assert marker["functions"][0]["status"] == "proved" and not marker["end_to_end"]
    rejected = report(work, seal, "bundle", "prove", image, "--heap", reject=True)
    assert rejected["obligation"] == "call_target" and not rejected["heap_checked"]
    assert rejected["elf_sha256"] == marker["elf_sha256"]
    print("PASS  A symbolic mark proof cannot discharge the general collector's runtime imports")


def package(work):
    src = (grove / "main.a").read_text()
    (work / "pod.json").write_text('{"name":"grove","entry":"main.a"}')
    (work / "main.a").write_text(src)
    for mode in ("prove", "check"):
        marker = report(work, sonar, "seal", mode, "--entry", "gc_mark_once")
        assert marker["functions"][0]["provider"] == "std" and not marker["end_to_end"]
        doc = report(work, sonar, "seal", mode, "--heap")
        assert doc["end_to_end"] == doc["heap_checked"] == (mode == "check")
        assert doc["allocations"] == doc["reclaimed"] == 12 and doc["survivors"] == 8
        assert doc["paths"] == 2 and doc["collections"] == 8 and doc["graph_slots"] == 48 and doc["graph_edges"] == 14
        assert doc["hol_bounds"] > 0 and doc["accesses"] > doc["hol_bounds"]
        assert len({f["address"] for f in doc["functions"] if f["symbol"] == "gc_pool_create"}) == 2
    (work / "pod.json").write_text('{"name":"grove","entry":"main.a","seal":"heap"}')
    assert report(work, sonar, "seal", "check")["heap_checked"]
    image = work / ".abyss/seal-cache/grove"
    run(work, image)
    run(work, image, "extra")
    cache = work / doc["certificate"]
    lock = work / "seal/heap.lock"
    raw, saved = cache.read_bytes(), lock.read_bytes()
    check = (seal, "bundle", "check", image, "--heap")
    lock.write_bytes(saved + b" ")
    report(work, *check, reject=True)
    forged = bytearray(raw[:-32])
    forged[-4] ^= 1
    forged += hashlib.sha256(forged).digest()
    cache.write_bytes(forged)
    lock.write_bytes(saved.replace(doc["cert_digest"].encode(), hashlib.sha256(forged).hexdigest().encode()))
    report(work, *check, reject=True)
    cache.write_bytes(raw)
    lock.write_bytes(saved)
    report(work, *check)
    image.write_bytes(image.read_bytes() + b"x")
    assert report(work, *check, reject=True)["obligation"] == "stale"
    for change, issue in (
        ("unused.value = 7", "generation"),
        ("replacement.right = unused", "dangling"),
        ("(root as &u64)[3] = 7", "generation"),
    ):
        modified = src.replace("replacement.left = root", change + "\n    replacement.left = root")
        if issue == "dangling":
            modified = modified.replace("if walk(replacement) != 45 { @trap() }",
                                        "more := .[replacement]\n    _ := pool.collect(as_slice(&more))")
        image = native(work, modified)
        d = report(work, seal, "bundle", "prove", image, "--heap", reject=True)
        assert d["obligation"] == issue, (change, d)
    print("PASS  Sonar verifies real graph collection, replay integrity, stale edges and recycled slots")


with tempfile.TemporaryDirectory() as tmp:
    for case in (machine, graphs, families, defaults, dynamic, package):
        work = Path(tmp) / case.__name__
        work.mkdir()
        case(work)
