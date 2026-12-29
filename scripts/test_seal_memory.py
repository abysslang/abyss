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
    if x.value != 42 { trap() }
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
            modified = modified.replace("if walk(replacement) != 45 { trap() }",
                                        "more := .[replacement]\n    _ := pool.collect(as_slice(&more))")
        image = native(work, modified)
        d = report(work, seal, "bundle", "prove", image, "--heap", reject=True)
        assert d["obligation"] == issue, (change, d)
    print("PASS  Sonar verifies real graph collection, replay integrity, stale edges and recycled slots")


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
    qualified = report(work, seal, "bundle", "prove", image, "--memory", "--entry", "left/value")
    assert qualified["functions"][0]["symbol"] == "value" and not qualified["end_to_end"]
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


def allocations(work):
    def probe(body, expected, profile="--dynamic"):
        image = native(work, 'mem :: import("std").mem\nmain :: fn() {\n' + body + '\n}')
        d = report(work, seal, "bundle", "prove", image, profile, reject=True)
        assert d["obligation"] == expected, (body, d["obligation"], d["hint"])
        assert d["code"] == "S610" and d["call_stack"] and d["pc"]
    image = native(work, """mem :: import("std").mem
main :: fn() {
    p := mem.malloc(8)
    p[7] = 41
    q := mem.realloc(p, 32)
    if q[7] != 41 { trap() }
    q[0] = 42
    r := mem.realloc(q, 1)
    if r[0] != 42 { trap() }
    mem.free(r)
}
""")
    run(work, image)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--dynamic")
        assert d["end_to_end"] == (mode == "check") and d["profile"] == "dynamic"
        assert d["blocks"] == d["released"] == 3 and d["reallocations"] == 2
    for other in ("--gc", "--memory"):
        report(work, seal, "bundle", "check", image, other, reject=True)
    probe("p := mem.malloc(8)\np[0] = 4", "leak")
    probe("p := mem.malloc(8)\nq := mem.realloc(p,16)\nif q[8] != 0 { trap() }\nmem.free(q)", "initialization")
    probe("p := mem.malloc(8)\nq := mem.realloc(p,1)\nq[1] = 1\nmem.free(q)", "bounds")
    probe("p := mem.malloc(8)\nmem.free(p+1)", "release")
    probe("p := mem.malloc(8)\nmem.free(p)\nmem.free(p)", "release")
    probe("p := mem.malloc(8)\np[8] = 1\nmem.free(p)", "bounds")
    probe("p := mem.malloc(8)\nif p[7] == 1 { trap() }\nmem.free(p)", "initialization")
    probe("p := mem.malloc(8)\nq := mem.realloc(p,16)\np[0] = 1\nmem.free(q)", "lifetime")
    arena = "a := Arena.new(64)\np := a.alloc(4)\np[0]=1\n"
    probe(arena + "p[4]=1\na.destroy()", "arena_bounds")
    probe(arena + "a.reset()\nq:=a.alloc(4)\nq[0]=2\np[0]=3\na.destroy()", "arena_generation")
    probe(arena + "q:=a.realloc(p,4,8)\nq[0]=1\np[0]=2\na.destroy()", "arena_generation")
    roots = "roots:=.[0 as u64]\nh:=GC.with_roots(8192,as_slice(&roots))\np:=h.alloc(16)\n"
    probe(roots + "q:=h.realloc(p,16,8)\nq[0]=1\np[0]=2\nh.destroy()", "generation", "--gc")
    probe(roots + "q:=h.realloc(p,16,8)\nq[8]=1\nh.destroy()", "slot_bounds", "--gc")
    probe(roots + "p[16]=1\nh.destroy()", "slot_bounds", "--gc")
    probe(roots + "h.collect()\nq:=h.alloc(16)\nq[0]=2\np[0]=1\nh.destroy()", "generation", "--gc")
    probe(roots + "h.collect()\nroots[0]=p as u64\nh.collect()\nh.destroy()", "dangling", "--gc")
    probe(roots + "p[0]=1\nh.destroy()", "coverage", "--gc")
    probe("h:=GC.new()\nh.alloc(8)\nh.collect()\nh.destroy()", "roots", "--gc")
    print("PASS  Dynamic profiles reject leaks, invalid accesses, stale generations and missing roots")


def pins(work):
    body = """main :: fn() {
    roots := .[0 as u64]
    h := GC.with_roots(100000,as_slice(&roots))
    defer h.destroy()
    x := h.alloc(512)
    y := h.alloc_atomic(128)
    *(x as &u64)=(y+31) as u64
    roots[0] = x as u64
    y[31] = 77
    if not h.pin(x+3) or not h.pin(x) { trap() }
    roots[0] = 0
    if h.collect()!=0 or y[31]!=77 { trap() }
    if not h.unpin(x+5) { trap() }
    h.retire(x)
    z := h.realloc(x,512,1024)
    if *(z as &u64) != (y+31) as u64 { trap() }
    x = h.realloc(x,512,256)
    if h.collect()!=1 or y[31]!=77 { trap() }
    if not h.unpin(x) or h.unpin(x) { trap() }
    if h.collect()!=2 { trap() }
}
"""
    for level in ("-O0", "-O2"):
        image = native(work, body, level)
        run(work, image)
        for mode in ("prove", "check"):
            d = report(work, seal, "bundle", mode, image, "--gc")
            assert d["pinned_roots"] == 2*d["paths"]
            assert d["collections"] == 3*d["paths"] and d["reclaimed"] == 3*d["paths"]
    for change in ("h.pin(x)", "x[0]=1"):
        image = native(work, body.replace("if h.collect()!=2 { trap() }", "h.collect()\n    " + change))
        d = report(work, seal, "bundle", "prove", image, "--gc", reject=True)
        assert d["obligation"] == ("pin" if change.startswith("h.") else "generation")
    print("PASS  Pin counts retain transitive edges until the last release and reject stale reuse")


def spans(work):
    image = native(work, """main :: fn() {
    roots := .[0 as u64]
    h := GC.with_roots(100000,as_slice(&roots))
    defer h.destroy()
    x := h.alloc(16)
    y := h.alloc_atomic(9001)
    *(x as &u64)=(y+9000) as u64
    roots[0]=(x+3) as u64
    y[9000]=19
    if h.collect()!=0 or y[9000]!=19 { trap() }
    roots[0]=0
    if h.collect()!=2 { trap() }
}
""")
    run(work, image)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--gc")
        assert d["spans"] == d["allocations"] == d["reclaimed"] == 2
        assert d["collections"] == 2 and d["graph_edges"] == 2
    print("PASS  Interior roots and edges retain large atomic allocations through the actual sweep")


def canopy(work):
    import shutil
    shutil.copytree(grove.parent / "canopy", work, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".abyss", "*.lock"))
    for mode in ("prove", "check"):
        d = report(work, sonar, "seal", mode)
        assert d["end_to_end"] == d["heap_checked"] == (mode == "check")
        assert d["requires_successful_allocation"] and d["profile"] == "gc"
        assert d["blocks"] == d["released"] and d["reallocations"] > 0
        assert d["arena_allocations"] and d["arena_resets"] == d["paths"] and d["arena_resizes"]
        assert d["allocations"] == 1538*d["paths"] and d["reclaimed"] == 1537*d["paths"]
        assert d["automatic_collections"] == d["pinned_roots"] == d["paths"]
        assert d["collections"] == 4*d["paths"]
        assert d["graph_edges"] > 2000 and d["hol_bounds"] > 0
        proved = [n for n in d["contracts"] if n["status"] == "proved"]
        assumed = [n for n in d["contracts"] if n["status"] == "assumed"]
        assert {n["symbol"] for n in assumed} == {"malloc", "free"}
        assert all(n["provider"] == "std" for n in proved)
        assert {n["symbol"] for n in proved} == set((work / "seal/uses").read_text().split())
        arena = next(n for n in proved if n["symbol"] == "arena_alloc")
        assert any(body["symbol"] == "new" for body in arena["inline"])
        assert any(len(n.get("instances", [])) >= 3 for n in d["contracts"])
    image = work / ".abyss/seal-cache/canopy"
    run(work, image)
    spec = work / "limit.spec.seal"
    sizes = (root / "pods/std/seal/specs/class_index.spec.seal").read_text()
    spec.write_text(sizes.replace("unroll 6", "unroll 5"))
    err = report(work, seal, "binary", image, spec, reject=True)
    assert err["obligation"] == "unroll_limit" and 4096 < int(err["counterexample"][0]["value"]) <= 8192
    for budget in ("0", "129", "1 unroll 2"):
        spec.write_text(sizes.replace("unroll 6", "unroll " + budget))
        report(work, seal, "binary", image, spec, reject=True)
    key = work / d["certificate"]
    data = key.read_bytes()
    key.write_bytes(data[:-33] + bytes([data[-33] ^ 1]) + data[-32:])
    assert report(work, sonar, "seal", "check", reject=True)["obligation"] == "stale"
    key.write_bytes(data)
    uses = work / "seal/uses"
    uses.write_text(uses.read_text().replace("arena_fits", ""))
    assert report(work, sonar, "seal", "check", reject=True)["obligation"] == "stale"
    uses.write_text("missing_contract")
    assert report(work, sonar, "seal", "prove", reject=True)["obligation"] == "contract"
    uses.write_text((grove.parent / "canopy/seal/uses").read_text())
    debug = native(work, (work / "main.a").read_text(), "-O0")
    run(work, debug)
    for mode in ("prove", "check"):
        debug_report = report(work, seal, "bundle", mode, debug, "--gc", "--library", "std",
                              root / "pods/std/seal")
        assert debug_report["end_to_end"] == (mode == "check")
        assert debug_report["elf_sha256"] != d["elf_sha256"]
        assert {n["symbol"] for n in debug_report["contracts"]} == {n["symbol"] for n in d["contracts"]}
        assert debug_report["allocations"] == 1538*debug_report["paths"]
        assert debug_report["pinned_roots"] == debug_report["paths"]
    reset = (root / "pods/std/seal/specs/arena_reset.spec.seal").read_text()
    spec.write_text(reset.replace("cleared(h,16,0)", "cleared(h,16,1)"))
    bad = report(work, seal, "binary", debug, spec, reject=True)
    assert bad["code"] == "S402" and bad["obligation"] == "invariant_store"
    print("PASS  Canopy replays the same std contracts, collections and arena reuse at -O0 and -O2")


def managed_process(work):
    tiny = """gc := cmpt GC.new()

main :: fn() {
    test := gc.box(100)
}
"""
    image = native(work, tiny)
    run(work, image)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--process")
        assert d["end_to_end"] == (mode == "check") and d["profile"] == "process"
        assert d["allocations"] == 1 and d["process_retained"] == d["blocks"] == 2
        assert d["captures"] == d["collections"] == 0 and not d["heap_checked"]
        assert not d["requires_root_exclusions"]
    (work / "pod.json").write_text(json.dumps({"name": "tiny", "version": "0.1.0", "entry": "main.a"}))
    assert report(work, sonar, "seal", "prove", "--process")["profile"] == "process"
    assert report(work, sonar, "seal", "check")["profile"] == "process"
    assert report(work, sonar, "seal", "prove", "--conservative", reject=True)["obligation"] == "coverage"
    for profile, reason in (("--conservative", "coverage"), ("--dynamic", "leak")):
        d = report(work, seal, "bundle", "prove", image, profile, reject=True)
        assert d["obligation"] == reason, d
    image = native(work, tiny.replace("test := ", 'leak := import("std").mem.malloc(8)\n    leak[0] = 3\n    test := '))
    assert report(work, seal, "bundle", "prove", image, "--process", reject=True)["obligation"] == "leak"
    image = native(work, tiny.replace("gc.box(100)", "gc.box(100)\n    gc.collect_from(Slice(u64).empty())"))
    assert report(work, seal, "bundle", "prove", image, "--conservative", reject=True)["obligation"] == "roots"
    for level in ("-O0", "-O2"):
        image = native(work, """gc := cmpt GC.new()
main :: fn() {
    p := gc.alloc_atomic(256)
    import("std").mem.mem_set(p, 1, 257)
}
""", level)
        err = report(work, seal, "bundle", "prove", image, "--process", reject=True)
        assert err["obligation"] == "slot_bounds" and err["symbol"] == "mem_set"
    print("PASS  Managed process return distinguishes allocation from a populated native collection")


def native_roots(work):
    image = native(work, """gc := cmpt GC.new()

main :: fn() {
    defer gc.destroy()
    cache: [560]&u8
    for i in 560 {
        ptr := gc.alloc_atomic(24)
        ptr[17] = i as u8
        cache[i] = ptr + 17
    }
    gc.collect()
    for i in 560 {
        if *cache[i] != i as u8 { trap() }
    }
}
""")
    run(work, image)
    for mode in ("prove", "check"):
        d = report(work, seal, "bundle", mode, image, "--conservative")
        assert d["end_to_end"] == d["heap_checked"] == (mode == "check")
        assert d["allocations"] == d["survivors"] == 560 and d["reclaimed"] == 0
        assert d["captures"] == d["collections"] == d["retries"] == 1
        assert d["stack_hits"] >= 560 and d["register_words"] == 13
        assert d["blocks"] == d["released"] and d["process_retained"] == 0
        assert d["requires_root_exclusions"] and d["ambiguous_words"] > 0
    data = image.read_bytes()
    for before, after, reason in (
        ("41575051524150415141524153", "41575151524150415141524153", "root_register"),
        ("4983c0084983e908", "4983c0104983e908", "root_read"),
        ("4a8904e749ffc4", "4a890ce749ffc4", "root_store"),
        ("4c89e04883c438", "4c89e84883c438", "root_count"),
    ):
        marker = bytes.fromhex(before)
        assert data.count(marker) == 1
        image.write_bytes(data.replace(marker, bytes.fromhex(after)))
        error = report(work, seal, "bundle", "prove", image, "--conservative", reject=True)
        assert error["obligation"] == reason and error["pc"], (reason, error)
    import struct
    tables = [struct.pack("<8Q", 0, size, size, 4, size + 8, 8, 0, 0) for size in range(8, 4096, 8)]
    table, = [pattern for pattern in tables if pattern in data]
    image.write_bytes(data.replace(table, table[:8] + bytes(8) + table[16:]))
    error = report(work, seal, "bundle", "prove", image, "--conservative", reject=True)
    assert error["obligation"] == "root_layout"
    image.write_bytes(data)
    cert = work / d["certificate"]
    blob = cert.read_bytes()
    cert.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
    report(work, seal, "bundle", "check", image, "--conservative", reject=True)
    print("PASS  Native register spills, interior stack roots, buffer retry and collector evidence")


def ledger(work):
    import shutil
    shutil.copytree(grove.parent / "ledger", work, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".abyss", "*.lock"))
    source = (work / "main.a").read_text()
    expected = set((work / "seal/uses").read_text().split())
    assert all(x not in source for x in ("with_roots", "collect", "pin(", "set_threshold", "extern"))
    for level in ("-O2", "-O0", "-O3"):
        image = work / ".abyss/seal-cache/ledger"
        if level != "-O2":
            image = native(work, source, level)
        for mode in ("prove", "check"):
            if level == "-O2":
                d = report(work, sonar, "seal", mode)
            else:
                d = report(work, seal, "bundle", mode, image, "--conservative", "--library", "std", root / "pods/std/seal")
            assert d["ok"] and d["profile"] == "conservative"
            assert d["end_to_end"] == d["heap_checked"] == d["replayed"] == (mode == "check")
            assert d["captures"] == d["collections"] == d["automatic_collections"] == 3
            assert d["register_words"] == 39 and d["stack_hits"] and d["global_hits"]
            assert d["conservative_hits"] == d["stack_hits"] + d["register_hits"] + d["global_hits"]
            assert d["allocations"] >= 1024 and d["reclaimed"] >= 500 and d["pinned_roots"] == 0
            assert d["survivors"] > 1000 and d["graph_edges"] > 1000
            assert d["blocks"] == d["released"] + d["process_retained"]
            assert d["batched_bytes"] > 2_000_000 and d["hol_bounds"] > 0
            assert d["ambiguous_words"] == sum(d[k] for k in ("numeric_candidates", "padding_words", "opaque_words", "saved_words"))
            assert "indeterminate-and-ambiguous-words-outside-managed-spans" in d["assumptions"]
            assert {c["symbol"] for c in d["contracts"] if c["status"] == "proved" and c["provider"] == "std"} == expected
            assert {"abyss_gc_read_roots", "abyss_gc_scan_range", "gc_trace"} <= {f["symbol"] for f in d["functions"]}
        run(work, image)
        assert (work / "seal/conservative.lock").is_file()
    print("PASS  Ledger checks automatic native GC, global history and managed collections at -O0, -O2 and -O3")


with tempfile.TemporaryDirectory() as tmp:
    for case in (machine, graphs, families, defaults, dynamic, package, scopes, nested_helpers, allocations, pins, spans, canopy,
                 managed_process, native_roots, ledger):
        work = Path(tmp) / case.__name__
        work.mkdir()
        case(work)
