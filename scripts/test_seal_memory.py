import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


root = Path(__file__).resolve().parents[1]
grove = root / "pods/seal/examples/grove"
compiler, seal, sonar = (Path(arg).resolve() for arg in sys.argv[1:])
env = dict(os.environ, ABYSS_DEV=str(root), ABYSS_COMPILER=str(compiler), ABYSS_SEAL=str(seal))


def run(work, *args, reject=False, dev=root):
    p = subprocess.run(args, cwd=work, env=dict(env, ABYSS_DEV=str(dev)), capture_output=True, timeout=120)
    assert p.returncode == int(reject), (args, p.returncode, p.stdout[-700:], p.stderr[-700:])
    return p.stdout


def report(work, *args, reject=False):
    d = json.loads(run(work, *args, "--json", reject=reject))
    assert d["ok"] != reject, d
    if reject:
        assert not d.get("end_to_end"), d
    return d


def native(work, source, level="-O2", dev=root):
    src = work / "main.a"
    src.write_text(source)
    run(work, compiler, "b", level, "--hosted", "--emit-obj", src, "test.o", dev=dev)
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
        d = report(work, seal, "bundle", "prove", image, reject=True)
        assert not d["memory_safety"] and not d["program_executed"]
        assert d.get("obligation") == expected and d["pc"], (body, d["error"])

    image = assemble("test %edi,%edi\nje 1f\nmov $7,%eax\nret\n1: xor %eax,%eax\nret")
    for mode in ("prove", "status", "check"):
        d = report(work, seal, "bundle", mode, image)
        assert d["end_to_end"] == d["certificate_checked"] == (mode == "check"), d
        assert d["memory_safety"] == (mode != "status")
        assert "profile" not in d and d["engine"] == "symbolic"
    for flag in ("memory", "heap", "gc", "conservative", "dynamic", "process"):
        f = subprocess.run([seal, "bundle", "prove", image, "--" + flag], cwd=work, capture_output=True)
        assert f.returncode == 2

    probe("test %edi,%edi\nje 1f\nret\n1: ud2", "trap")
    probe("movq $1,(%rsp)\nret", "stack_bounds")
    probe("sub $8,%rsp\nmovw $3,7(%rsp)\nadd $8,%rsp\nret", "stack_bounds")
    probe("sub $8,%rsp\nmovl $2,(%rsp)\nmovq (%rsp),%rax\nadd $8,%rsp\nret", "initialized")
    probe("mov (%rdi),%rax\nret", "decode")
    probe("xor %ebx,%ebx\nret", "abi_callee_saved")
    probe("std\nret", "abi_direction")
    probe("sub $8,%rsp\ncall leaf\nmov (%rax),%rax\nadd $8,%rsp\nret", "escape",
          ".type leaf,@function\nleaf: push %rbp\nmov %rsp,%rax\npop %rbp\nret\n.size leaf,.-leaf")
    probe("lea item(%rip),%rax\nmovq $2,(%rax)\nret", "bounds",
          ".data\n.type item,@object\nitem: .long 1\n.size item,.-item")
    probe("mov $0,%edx\nmov $0,%ecx\ndivq %rcx\nret", "division")
    probe("jmp *%rax", "decode")
    probe("sub $8,%rsp\ncall *%rax\nadd $8,%rsp\nret", "call_target")
    probe("sub $8,%rsp\ncall *%rsp\nadd $8,%rsp\nret", "call_target")
    probe("sub $8,%rsp\ncall *1(%rsp)\nadd $8,%rsp\nret", "stack_bounds")
    probe("1: jmp 1b", "cfg_exit")
    print("PASS  Symbolic entry, unknown branches, invalid aliases, bounds, ABI and retired flags")


def dispatch(work):
    source = (grove.parent / "dispatch/main.a").read_text()
    for level in ("-O0", "-O2"):
        d = verify(work, native(work, source, level))
        assert [edge["target"] for edge in d["dispatches"]] == ["step", "reset"]
        main = next(f for f in d["functions"] if f["symbol"] == "main")
        pinned = {(f["symbol"], f["address"]) for f in main["inline"]}
        assert all((edge["target"], edge["address"]) in pinned for edge in d["dispatches"])
    image = native(work, source.replace("self.value += n", "self.value += n + 1"))
    failure = report(work, seal, "bundle", "prove", image, *library, reject=True)
    assert failure["obligation"] == "trap" and not failure["program_executed"]

    def table(update="", bad="mov $42,%eax", operand="8(%rsp)"):
        assembly = f""".text
.globl main
.type main,@function
main:
    sub $24,%rsp
    lea left(%rip),%rax
    lea right(%rip),%r11
    test %edi,%edi
    jz 1f
    mov %r11,%rax
1:
    mov %rax,8(%rsp)
    {update}
    call *{operand}
    add $24,%rsp
    cmp $42,%eax
    jne 2f
    ret
2:
    ud2
.size main,.-main
.type left,@function
left: mov $42,%eax
    ret
.size left,.-left
.type right,@function
right: {bad}
    ret
.size right,.-right
"""
        (work / "table.S").write_text(assembly)
        run(work, "gcc", "-no-pie", "table.S", "-o", "table")
        return work / "table"

    image = table()
    d = verify(work, image)
    cert = work / d["certificate"]
    trace = bytearray(cert.read_bytes()[:-32])
    event = trace.index(b"\xff" + (0x44495350).to_bytes(4, "little"), 104)
    trace[event + 9] ^= 1
    forged = trace + hashlib.sha256(trace).digest()
    cert.write_bytes(forged)
    lock = work / "seal/seal.lock"
    lock.write_text(lock.read_text().replace(d["cert_digest"], hashlib.sha256(forged).hexdigest()))
    invalid = report(work, seal, "bundle", "check", image, *library, reject=True)
    assert "S507" in invalid["error"] and not invalid["certificate_checked"], invalid["error"]
    assert {edge["target"] for edge in d["dispatches"]} == {"left", "right"}
    assert len({edge["pc"] for edge in d["dispatches"]}) == 1
    for setup, operand in (("mov 8(%rsp),%r11", "%r11"), ("mov $1,%r10", "(%rsp,%r10,8)")):
        d = verify(work, table(setup, operand=operand))
        assert {edge["target"] for edge in d["dispatches"]} == {"left", "right"}
    for operand, obligation in (("16(%rsp)", "initialized"), ("24(%rsp)", "stack_bounds")):
        d = report(work, seal, "bundle", "prove", table(operand=operand), reject=True)
        assert d["obligation"] == obligation and d["pc"], d["error"]
    d = verify(work, table("mov %r11,8(%rsp)"))
    assert [edge["target"] for edge in d["dispatches"]] == ["right"]
    d = report(work, seal, "bundle", "prove", table(bad="mov $43,%eax"), reject=True)
    assert d["obligation"] == "trap" and d["counterexample"]
    for change in ("movq $0,8(%rsp)", "add $1,%r11\nmov %r11,8(%rsp)", "mov %rdi,8(%rsp)"):
        d = report(work, seal, "bundle", "prove", table(change), reject=True)
        assert d["obligation"] == "call_target" and not d["memory_safety"], d
    specs = work / "seal/specs"
    specs.mkdir(parents=True, exist_ok=True)
    for name in ("left", "right"):
        (specs / f"{name}.spec.seal").write_text(f"fn {name}() -> u64\nensures result == 42\n")
    d = verify(work, table())
    assert {edge["target"] for edge in d["dispatches"]} == {"left", "right"}
    assert {"left", "right"} <= {row["symbol"] for row in d["functions"] if row["status"] == "proved"}
    main = next(row for row in d["functions"] if row["symbol"] == "main")
    assert not main.get("inline") and set(main["callees"]) == {"left", "right"}
    report(work, seal, "bundle", "prove", table(bad="mov $43,%eax"), *library, reject=True)
    print("PASS  Dyn narrowing, guarded method sets, table replacement and modular dispatch")


def families(work):
    image = native(work, (grove / "main.a").read_text(), "-O0")
    src = (grove / "vector.spec.seal").read_text()
    specs = work / "seal/specs"
    specs.mkdir(parents=True, exist_ok=True)
    spec = specs / "is_empty.spec.seal"
    spec.write_text(src)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--entry", "is_empty")
        assert len({f["address"] for f in d["functions"][0]["instances"]}) == 2
        assert not d["end_to_end"]
    spec.write_text(src.replace(" instances", ""))
    report(work, seal, "bundle", "prove", image, "--entry", "is_empty", reject=True)
    spec.write_text(src)
    a = ".text\n.type is_empty,@function\nis_empty: cmpq $0,24(%rdi)\nsete %al\nret\n.size is_empty,.-is_empty\n"
    b = ".text\n.type is_empty,@function\nis_empty: xor %eax,%eax\nret\n.size is_empty,.-is_empty\n"
    (work / "one.S").write_text(a + ".globl main\nmain: ret\n")
    (work / "two.S").write_text(b)
    run(work, "gcc", "-no-pie", "one.S", "two.S", "-o", "mixed")
    bad = report(work, seal, "bundle", "prove", work / "mixed", "--entry", "is_empty", reject=True)
    assert "witness" in bad["error"].lower() or "ensures" in bad["error"], bad
    print("PASS  One contract checks all linked list instances and rejects a bad second body")


def scopes(work):
    image = native(work, """First :: struct {
    value :: fn(n u64) u64 { n+1 }
}
Second :: struct {
    value :: fn(n u64) u64 { n+2 }
}
left :: fn(n u64) u64 { First.value(n) }
right :: fn(n u64) u64 { Second.value(n) }
main :: fn() {
    if left(1)+right(2)!=6 { trap() }
}
""", "-O0")
    spec = work / "value.spec.seal"
    for suffix, code in [("", "S502"), (" from left", ""), (" from main/main/right", "S402"),
                         (" from missing", "S502"), (" instances", "S402")]:
        spec.write_text(f"fn value(n:u64) -> u64{suffix} ensures result == n+1")
        d = report(work, seal, "binary", image, spec, reject=bool(code))
        if code:
            assert d["code"] == code, d
    for mode in ("prove", "check"):
        report(work, seal, "bundle", mode, image)
    print("PASS  Local ELF bodies resolve through unique direct calls without exported wrappers")


def nested_helpers(work):
    chain = [f"level{i} :: fn(n u64) u64 {{ level{i + 1}(n)+1 }}" for i in range(9)]
    chain.append("level9 :: fn(n u64) u64 { n }")
    chain.append("main :: fn() { if level0(5)!=14 { trap() } }")
    image = native(work, "\n".join(chain), "-O0")
    spec = work / "nested.spec.seal"

    def contract(start, end):
        hints = " ".join(f"inline(level{i})" for i in range(start + 1, end + 1))
        spec.write_text(f"fn level{start}(n:u64) -> u64 {hints} ensures result == n+{9-start}")

    contract(1, 9)
    d = report(work, seal, "binary", image, spec)
    assert len(d["calls"]) == 8 and all(edge["kind"] == "inline" for edge in d["calls"])
    for start, end in ((0, 9), (1, 8)):
        contract(start, end)
        d = report(work, seal, "binary", image, spec, reject=True)
        assert d["obligation"] == "call_target", d
    recursive = native(work, """cycle :: fn(n u64) u64 {
    if n==0 { ret 0 }
    cycle(n-1)+1
}
start :: fn(n u64) u64 { cycle(n) }
main :: fn() { if start(1)!=1 { trap() } }
""", "-O0")
    spec.write_text("fn start(n:u64) -> u64 inline(cycle) ensures result == n")
    d = report(work, seal, "binary", recursive, spec, reject=True)
    assert d["obligation"] == "call_target", d
    print("PASS  Explicit nested helpers require a complete acyclic chain within the depth limit")


library = ("--library", "std", root / "pods/std/seal")


def verify(work, image, *args):
    image.chmod(0o600)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, *library, *args)
        assert not d["program_executed"] and d["engine"] == "symbolic"
        assert d["certificate_checked"] == (mode == "check")
        assert d["memory_safety"] == (d["entry"] == "main")
        assert d["end_to_end"] == (mode == "check" and d["entry"] == "main")
    return d


def safety(work):
    base = """mem :: import("std").mem
main :: fn() {
    p := mem.malloc(32)
    if p == null() { ret }
    BODY
}
"""
    def reject(body, why):
        image = native(work, base.replace("BODY", body))
        d = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert d.get("obligation") == why and not d["memory_safety"], (body, d["error"])

    reject("p[32]=1\nmem.free(p)", "bounds")
    reject("mem.free(p)\np[0]=1", "lifetime")
    reject("mem.free(p)\nmem.free(p)", "lifetime")
    reject("p[0]=1", "leak")
    reject("p[0]=p[1]\nmem.free(p)", "initialized")
    reject("mem.mem_set(p,0,8)\np[0]=p[8]\nmem.free(p)", "initialized")
    reject("q:=mem.realloc(p,64)\nif q==null() { ret }\nmem.free(q)", "leak")
    reject("q:=mem.realloc(p,64)\nif q==null() { mem.free(p), ret }\np[0]=7\nmem.free(q)", "lifetime")
    verify(work, native(work, base.replace("BODY", """p[0]=31
    q:=mem.realloc(p,64)
    if q==null() { mem.free(p), ret }
    if q[0]!=31 { trap() }
    mem.free(q)""")))
    verify(work, native(work, """main :: fn() {
        v := List(u64).empty(alloc.os_handle())
        defer v.destroy()
        if v.try_push(100) and v.pop()!=100 { trap() }
    }"""))
    disjoint = """q := mem.malloc(16)
    if q == null() { mem.free(p), ret }
    if (q + 15) as u64 - p as u64 < 32 { trap() }
    mem.free(q)
    mem.free(p)"""
    verify(work, native(work, base.replace("BODY", disjoint)))
    reject(disjoint.replace("q + 15", "p + 15"), "trap")
    reject(disjoint.replace("q + 15", "q + 16"), "trap")
    print("PASS  Symbolic allocation failure, resize, initialization, leak, release and generic List")


def address_deltas(work):
    source = """mem :: import("std").mem
distance :: fn(x, y &u8) u64 { x as u64 - y as u64 }
main :: fn() {
    a := mem.malloc(32)
    if a == null() { ret }
    defer mem.free(a)
    b := mem.malloc(32)
    if b == null() { ret }
    defer mem.free(b)
    prior := distance(a + 3, b + 5)
    if prior != distance(a + 3, b + 5) { trap() }
}
"""
    verify(work, native(work, source, "-O0"))
    for pair in ("a + 4, b + 5", "a + 3, b + 6", "b + 3, a + 5"):
        image = native(work, source.replace("prior != distance(a + 3, b + 5)", f"prior != distance({pair})"), "-O0")
        image.chmod(0o600)
        err = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert err["obligation"] == "trap" and not err["program_executed"], err["error"]
    print("PASS  Address difference reuse respects operand order, allocation identity and offsets")


def aligned_fields(work):
    source = """mem :: import("std").mem
main :: fn() {
    raw := mem.malloc(64)
    if raw == null() { ret }
    defer mem.free(raw)
    p := ((raw as u64 + 31) & ~(31 as u64)) as &u8
    word := p as &u64
    *word = 0x1122334455667788
    if *(p as &u32) != 0x55667788 or *((p + 4) as &u32) != 0x11223344 { trap() }
}
"""
    verify(work, native(work, source, "-O0"))
    patched = source.replace("    if *", "    p[4] = 0\n    if *")
    verify(work, native(work, patched.replace("0x11223344 {", "0x11223300 {"), "-O0"))
    for bad in (source.replace("0x11223344 {", "0x11223345 {"),
                source.replace("p + 4", "p + 8"),
                patched):
        d = report(work, seal, "bundle", "prove", native(work, bad, "-O0"), *library, reject=True)
        assert d["obligation"] in ("trap", "alias", "initialized"), d
    print("PASS  Aligned subword loads, missing bytes and intervening writes")


def fill_ranges(work):
    source = """mem :: import("std").mem
main :: fn() {
    p := mem.malloc(8208)
    if p == null() { ret }
    defer mem.free(p)
    mem.mem_set(p + 8, 0x85, 8192)
    if p[8] != 0x85 or p[8199] != 0x85 { trap() }
    if *((p + 8192) as &u64) != 0x8585858585858585 { trap() }
    p[8] = 4
    if p[8] != 4 or p[9] != 0x85 { trap() }
}
"""
    verify(work, native(work, source))
    for old, new, why in (("p[8199]", "p[8200]", "initialized"), ("p[8199]", "p[7]", "initialized"),
                          ("p[8] != 4", "p[8] != 0x85", "trap"), ("0x85, 8192", "0x85, 8201", "call_pre")):
        image = native(work, source.replace(old, new))
        image.chmod(0o600)
        err = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert err["obligation"] == why and not err["program_executed"], err["error"]
    print("PASS  Large interior fills, exact byte limits, overlapping writes and frame failures")


def retention(work):
    graph = """mem :: import("std").mem
Node :: struct { next &Node }
head: &Node = 0 as &Node
main :: fn() {
    a := mem.malloc(info(Node).size) as &Node
    if a == null() { ret }
    b := mem.malloc(info(Node).size) as &Node
    if b == null() { mem.free(a as &u8), ret }
    a.next = b
    b.next = a
    head = a
    LAST
}
"""
    verify(work, native(work, graph.replace("LAST", "")))
    for last in ("head = 0 as &Node", "a.next = a", "mem.free(a as &u8)"):
        image = native(work, graph.replace("LAST", last))
        d = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert d["obligation"] == "leak" and not d["memory_safety"], d
    print("PASS  Retention requires a live path from static storage even for cyclic objects")


def induction(work):
    code = """mem :: import("std").mem
write :: fn(dst &u8, n u64) {
    i: u64 = 0
    while i < n {
        dst[i] = i as u8
        i += 1
    }
}
main :: fn() {
    p := mem.malloc(LENGTH)
    if p == null() { ret }
    defer mem.free(p)
    write(p,LENGTH)
    if p[LENGTH-1]==7 { p[0]=1 }
}
"""
    stats = []
    for length in (32, 1000000, 4294967296):
        image = native(work, code.replace("LENGTH", str(length)))
        d = verify(work, image)
        assert d["loops"] == 1 and d["steps"] < 160, d
        stats.append(d["steps"])
    assert max(stats) - min(stats) < 12, stats
    for old, new, kind in [
        ("i < n", "i <= n", "bounds"),
        ("i += 1", "i += 2", "initialized_step"),
        ("dst[i] = i as u8", "if i!=5 { dst[i] = i as u8 }", "initialized_step"),
        ("LENGTH-1", "LENGTH", "bounds"),
    ]:
        image = native(work, code.replace(old, new).replace("LENGTH", "1024"))
        d = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert d.get("obligation") == kind, (new, d["error"])
    print("PASS  Symbolic prefix induction from 32 bytes to 4 GiB, skipped stores and bounds")


def strides(work):
    image = native(work, """slot :: fn(base &u8, index, stride u64) &u8 { base + index * stride }
main :: fn() {
    items := .[ 23 as u8, 41 ]
    if *slot(&items[0],1,1)!=41 { trap() }
}
""", "-O0")
    spec = work / "slots.spec.seal"
    source = """fn slot(p:ptr, idx:u64, stride:u64) -> ptr
region(p,n*stride)
requires GUARD
ensures base(result) == p
ensures offset(result) == idx*stride
ensures fits(result,stride)
"""
    for count, guard, valid in (
        (2048, "idx < 2048 and stride <= 8192", True),
        (2048, "idx == 2048 and stride == 8", False),
        (2, "idx == 1 and stride == 0x8000000000000000", False),
        (0x8000000000000000, "idx == 0 and stride == 2", False),
    ):
        spec.write_text(source.replace("n*stride", f"{count}*stride").replace("GUARD", guard))
        d = report(work, seal, "binary", image, spec, reject=not valid)
        if not valid:
            assert d["code"] == "S402" and d["counterexample"], d
    print("PASS  Symbolic element bounds reject the end index and both product overflows")


def modules(work):
    source = (grove.parent / "canopy/main.a").read_text()
    d = verify(work, native(work, source, "-O0"), "--entry", "allocation_bytes")
    sizes = next(item for item in d["functions"] if item["symbol"] == "allocation_bytes")
    assert sizes["provider"] == "std" and len(sizes["instances"]) >= 3
    image = native(work, source)
    for name in (grove.parent / "canopy/seal/uses").read_text().split():
        d = verify(work, image, "--entry", name)
        row = next(item for item in d["functions"] if item["symbol"] == name)
        assert row["provider"] == "std" and row["status"] == "proved"
        if name == "next_cap":
            assert len(row["instances"]) >= 3
    spec = work / "limit.spec.seal"
    sizes = (root / "pods/std/seal/specs/class_index.spec.seal").read_text()
    spec.write_text(sizes.replace("unroll 6", "unroll 5"))
    err = report(work, seal, "binary", image, spec, reject=True)
    assert err["obligation"] == "unroll_limit" and 4096 < int(err["counterexample"][0]["value"]) <= 8192
    for budget in ("0", "129", "1 unroll 2"):
        spec.write_text(sizes.replace("unroll 6", "unroll " + budget))
        report(work, seal, "binary", image, spec, reject=True)
    image = native(work, (grove.parent / "functions/functions.a").read_text())
    verify(work, image, "--entry", "mem_eq")
    box = "gc := cmpt GC.new()\nmain :: fn() { test := gc.box(100) }"
    image = native(work, box, "-O0")
    for name in ("bit", "class_stride", "first_page", "last_page"):
        verify(work, image, "--entry", name)
    image = native(work, box)
    verified = verify(work, image)
    symbols = {f["symbol"] for f in verified["functions"] if f["status"] == "proved"}
    assert {"gc_mark_once", "take", "reset_marks"} <= symbols
    mark = (root / "pods/std/seal/specs/gc_mark_once.spec.seal").read_text()
    spec.write_text(mark.replace("before | mask", "before"))
    err = report(work, seal, "binary", image, spec, reject=True)
    assert err["obligation"] == "ensures" and err["counterexample"], err
    slot = (root / "pods/std/seal/specs/take.spec.seal").read_text()
    spec.write_text(slot)
    assert report(work, seal, "binary", image, spec)["nodes"] == 0
    spec.write_text(slot.replace("stride >= 16", "stride < 8 and stride >= 16"))
    assert report(work, seal, "binary", image, spec, reject=True)["code"] == "S505"
    reset = (root / "pods/std/seal/specs/reset_marks.spec.seal").read_text()
    fill = (root / "pods/std/seal/specs/mem_set.spec.seal").read_text()
    for broken, reason in [
        (reset.replace("readonly(marked)", "readonly(allocated)"), "permission"),
        (reset.replace("== marked", "== allocated"), "ensures"),
        (reset.replace("fill(allocated,0", "fill(allocated,1"), "ensures"),
        (reset.replace("modifies(span,105,1)", ""), "frame"),
    ]:
        spec.write_text(fill + broken)
        d = report(work, seal, "binary", image, spec, reject=True)
        assert d.get("obligation") == reason, d
    other = native(work, "take :: fn(n u64) u64 { n+1 }\nmain :: fn() { if take(4)!=5 { trap() } }", "-O0")
    assert all(f["symbol"] != "take" for f in verify(work, other)["functions"])
    print("PASS  Library contracts, real GC allocation and invalid span transitions")


def atlas(work):
    source = """main :: fn() {
    a := Arena.new(2048)
    defer a.destroy()
    ids := List(u64).empty(&a)
    if not ids.try_push(7) { ret }
    items := Map(u64, u64).with_cap(&a, 17)
    if items.cap != 32 { trap() }
    items.insert(ids.last(), 42)
    p := items.get(7)
    if p == null() or *p != 42 { trap() }
}
"""
    d = verify(work, native(work, source))
    assert {"next_pow2_min16", "arena_alloc", "next_cap"} <= {
        f["symbol"] for f in d["functions"] if f["provider"] == "std" and f["status"] == "proved"
    }
    for wrong in ("items.cap != 16", "*p != 43"):
        source_bad = source.replace("items.cap != 32" if "cap" in wrong else "*p != 42", wrong)
        image = native(work, source_bad)
        image.chmod(0o600)
        err = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert err["obligation"] == "trap" and not err["program_executed"], err["error"]
    print("PASS  Shared Arena list and map, capacity rounding, indexed probing and stored value")


def reclamation(work):
    source = """gc := cmpt GC.new()

allocate :: fn() bool {
    gc.box(27) != null()
}

main :: fn() {
    if not allocate() { ret }
    freed := gc.collect()
    if freed > 1 or freed + gc.live_objects != 1 { trap() }
}
"""
    verified = verify(work, native(work, source))
    assert verified["snapshot_words"] > 0
    wrong = source.replace("freed > 1 or freed + gc.live_objects != 1", "freed != 0")
    image = native(work, wrong)
    image.chmod(0o600)
    err = report(work, seal, "bundle", "prove", image, *library, reject=True)
    assert err["obligation"] == "trap" and err["counterexample"], err
    print("PASS  Live and reclaimed object accounting includes possible reclamation")


def conservative(work):
    live = """gc := cmpt GC.new()

main :: fn() {
    test := gc.box(100)
    if test == null() { ret }
    before := gc.collections
    freed := gc.collect()
    if freed != 0 or gc.live_objects != 1 or *test != 100 or not gc.contains(test as &u8) { trap() }
    *test = 101
}
"""
    verified = verify(work, native(work, live))
    assert verified["checks"] > 0 and verified["loops"] > 0
    assert min(verified[k] for k in ("snapshot_words", "scan_windows", "cell_summaries")) > 0
    main = next(f for f in verified["functions"] if f["symbol"] == "main")
    assert {"abyss_gc_read_roots", "abyss_gc_scan_range", "mark_words", "sweep", "contains"} <= {
        row["symbol"] for row in main["inline"]
    }
    assert {"gc_mark_once", "take", "reset_marks"} <= set(main["callees"])
    twice = live.replace("freed := gc.collect()", "freed := gc.collect()\n    freed += gc.collect()")
    again = verify(work, native(work, twice))
    assert again["snapshot_words"] > verified["snapshot_words"]
    wrong = live.replace("*test = 101", "if gc.collections != before { trap() }")
    bad = native(work, wrong)
    bad.chmod(0o600)
    err = report(work, seal, "bundle", "prove", bad, *library, reject=True)
    assert err["obligation"] == "trap" and err["counterexample"], err
    assert not err["program_executed"] and not err["memory_safety"]
    for element in ("i32", "u64"):
        src = f"""gc := cmpt GC.new()

main :: fn() {{
    items := List({element}).empty(&gc)
    if not items.try_push(21) {{ ret }}
    if not items.try_push(34) {{ trap() }}
    _ := gc.collect()
    if items.get(0) + items.last() != 55 or not gc.contains(items.ptr as &u8) {{ trap() }}
}}
"""
        result = verify(work, native(work, src))
        assert not (work / "seal/specs").exists()
        deps = {f["symbol"] for f in result["functions"] if f["provider"] == "std"}
        assert {"take", "reset_marks", "next_cap"} <= deps
    infallible = native(work, """gc := cmpt GC.new()
main :: fn() {
    items := List(i32).new(&gc)
    items.push(99)
}
""")
    infallible.chmod(0o600)
    err = report(work, seal, "bundle", "prove", infallible, *library, reject=True)
    assert err["obligation"] == "trap" and any(
        item["name"] == "allocation_failed" and item["value"] == "1"
        for item in err["counterexample"]
    ), err
    reef = (grove.parent / "reef/main.a").read_text()
    paired = """gc := cmpt GC.new()

main :: fn() {
    items := List(&u64).empty(&gc)
    value := gc.box(27 as u64)
    if value == null() or not items.try_push(value) { ret }
    _ := gc.collect()
    if *items.last() != 27 or not gc.contains(items.last() as &u8) { trap() }
}
"""
    same_class = reef.replace("    if not row.try_push(14)", "    if not row.try_reserve(40) { ret false }\n    if not row.try_push(14)")
    assert same_class != reef
    for source in (same_class, reef, paired):
        d = verify(work, native(work, source))
        assert d["cell_summaries"] > 0 and d["scan_windows"] > 0
        assert {"take", "gc_mark_once", "next_cap"} <= {
            f["symbol"] for f in d["functions"] if f["provider"] == "std" and f["status"] == "proved"
        }
    assert not (work / "seal/specs").exists()
    print("PASS  Conservative roots, post-sweep membership, nonvacuity and nested generic GC lists")


def automatic(work):
    source = """gc := cmpt GC.new()

main :: fn() {
    row := List(i32).empty(&gc)
    if not row.try_push(14) or not row.try_push(28) { ret }
    page := gc.alloc_atomic(1048576)
    if page != null() {
        if page[1048575] != 0 { trap() }
        page[1048575] = 7
    }
    if not gc.contains(row.ptr as &u8) or row.last() + row.get(0) != 42 { trap() }
}
"""
    d = verify(work, native(work, source))
    assert min(d[k] for k in ("snapshot_words", "scan_windows", "cell_summaries")) > 0
    for wrong in ("gc.collections != 0", "page[1048575] == 0"):
        image = native(work, source.replace("page[1048575] != 0", wrong))
        image.chmod(0o600)
        err = report(work, seal, "bundle", "prove", image, *library, reject=True)
        assert err["obligation"] == "trap" and err["counterexample"], err["error"]
    reef = (grove.parent / "reef/main.a").read_text()
    assert reef.count("_ := gc.collect()") == 1
    pressure = reef.replace("_ := gc.collect()", """before := gc.collections
    page := gc.alloc_atomic(1048576)
    if gc.collections - before > 1 { trap() }
    if page != null() {
        if page[1048575] != 0 { trap() }
        page[1048575] = 7
    }""")
    d = verify(work, native(work, pressure))
    assert min(d[k] for k in ("snapshot_words", "scan_windows", "cell_summaries")) > 0
    assert not (work / "seal/specs").exists()
    assert (work / d["certificate"]).stat().st_size <= 64 * 1024 * 1024
    image = native(work, pressure.replace("gc.collections - before > 1", "gc.collections != before"))
    image.chmod(0o600)
    err = report(work, seal, "bundle", "prove", image, *library, reject=True)
    assert err["obligation"] == "trap" and err["pc"] and not err["program_executed"], err["error"]
    names = {item["name"] for item in err["counterexample"]}
    assert "allocation_failed" in names and not names.intersection({"argc", "argv"}), names
    print("PASS  Default GC pressure, nested list membership and values without explicit collection")


def panel(work):
    source = (grove.parent / "panel/main.a").read_text()
    d = verify(work, native(work, source))
    reads = [edge for edge in d["dispatches"] if edge["target"] == "read"]
    assert len({edge["address"] for edge in reads}) == 2
    assert len({edge["pc"] for edge in reads}) == 1
    assert d["snapshot_words"] and d["scan_windows"] and d["cell_summaries"]
    assert not (work / "seal/specs").exists()
    print("PASS  A GC list of two dynamic receivers survives collection and dispatches both generic methods")


def missing_edge(work):
    for pod in ("core", "std"):
        shutil.copytree(root / "pods" / pod, work / "pods" / pod, ignore=shutil.ignore_patterns(".abyss"))
    collector = work / "pods/std/alloc/gc.a"
    original = collector.read_text()
    edge = "self.mark_words(self.worklist.pop())"
    assert original.count(edge) == 1
    collector.write_text(original.replace(edge, "_ := self.worklist.pop()"))
    reef = (grove.parent / "reef/main.a").read_text()
    image = native(work, reef, dev=work)
    image.chmod(0o600)
    err = report(work, seal, "bundle", "prove", image, *library, reject=True)
    assert err["obligation"] == "trap" and err["counterexample"], err["error"]
    assert err["failed_symbol"] == "main" and err["snapshot_words"] > 0
    assert not err["program_executed"] and not err["memory_safety"]
    assert not (work / "seal/seal.lock").exists()
    print("PASS  Dropping transitive heap scanning invalidates nested list membership")


def harbor(work):
    pod = grove.parent / "harbor"
    for name in ("main.a", "pod.json"):
        (work / name).write_bytes((pod / name).read_bytes())
    for mode in ("prove", "check", "status"):
        d = report(work, sonar, "seal", mode)
        assert d["end_to_end"] == (mode == "check")
        assert d["memory_safety"] == (mode != "status")
        assert not d["program_executed"]
        assert not (work / "seal/specs").exists()
        deps = {f["symbol"] for f in d["functions"] if f["provider"] == "std"}
        assert {"arena_alloc", "class_index", "mem_zero", "next_cap", "reset_marks", "take"} <= deps, deps
    key = work / d["certificate"]
    data = key.read_bytes()
    assert hashlib.sha256(data).hexdigest() == d["cert_digest"]
    key.write_bytes(data[:-33] + bytes([data[-33] ^ 1]) + data[-32:])
    assert "stale" in report(work, sonar, "seal", "check", reject=True)["error"]
    key.write_bytes(data)
    uses = work / "seal/uses"
    uses.write_text("missing_contract")
    assert "unreachable" in report(work, sonar, "seal", "check", reject=True)["error"]
    print("PASS  Harbor ELF, implicit main safety, List, Arena, GC, stale evidence and coverage")


for test in (machine, dispatch, scopes, families, nested_helpers, safety, address_deltas, aligned_fields, fill_ranges, retention,
             induction, strides, modules, atlas, automatic, conservative, panel, missing_edge, reclamation, harbor):
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
