import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def frame(payload):
    return b"Content-Length: %d\r\n\r\n%s" % (len(payload), payload)


def message(method, params=None, request=None):
    event = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        event["params"] = params
    if request is not None:
        event["id"] = request
    return frame(json.dumps(event).encode())


def messages(stream):
    while stream:
        header, stream = stream.split(b"\r\n\r\n", 1)
        length = int(header.split(b": ")[1])
        assert len(stream) >= length, stream
        yield json.loads(stream[:length])
        stream = stream[length:]


def opened(uri, text, version=1):
    return message("textDocument/didOpen", {
        "textDocument": {"uri": uri, "languageId": "abyss", "text": text, "version": version},
    })


def changed(uri, version, text):
    return message("textDocument/didChange", {
        "textDocument": {"uri": uri, "version": version},
        "contentChanges": [{"text": text}],
    })


def lookup(method, uri, request, line, column):
    return message("textDocument/" + method, {
        "textDocument": {"uri": uri}, "position": {"line": line, "character": column},
    }, request)


def run(server, root, requests, status=0):
    process = subprocess.run(
        [server, "--stdio"], cwd=root, input=b"".join(requests),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45,
    )
    assert process.returncode == status, (process.returncode, process.stdout, process.stderr)
    return list(messages(process.stdout)), process.stderr


def incremental(server, root):
    app = root / "incremental.a"
    sibling = root / "unrelated.a"
    module = root / "inc_dep.a"
    module.write_text("compute :: fn() i32 { 2 }\n")
    text = (
        'dep :: import("./inc_dep")\r\n'
        'main :: fn() i32 { label := "😀", dep.compute() }\r\n'
    )
    app.write_text(text, newline="")
    other = 'main :: fn() i32 { cmpt { print("one analysis only"), 0 } }\n'
    sibling.write_text(other)
    uri, other_uri = app.as_uri(), sibling.as_uri()
    column = len(text.splitlines()[1].split("compute")[0].encode("utf-16-le")) // 2
    span = lambda left, right: {
        "start": {"line": 1, "character": left}, "end": {"line": 1, "character": right},
    }
    edits = [
        {"range": span(column, column + len("compute")), "text": "missing"},
        {"range": span(column, column + len("missing")), "text": "compute"},
    ]
    events, stderr = run(server, root, [
        message("initialize", {"rootUri": root.as_uri()}, 0),
        opened(uri, text),
        opened(other_uri, other),
        lookup("hover", other_uri, 1, 0, 0),
        lookup("hover", uri, 2, 1, column),
        message("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 2}, "contentChanges": edits[:1],
        }),
        lookup("definition", uri, 3, 1, column),
        message("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 3}, "contentChanges": edits,
        }),
        lookup("definition", uri, 4, 1, column),
        lookup("definition", uri, 5, 1, column),
        changed(uri, 2, "unrecognized :: 0"),
        lookup("definition", uri, 6, 1, column),
        message("shutdown", request=7),
        message("exit"),
    ])
    replies = {event["id"]: event["result"] for event in events if "id" in event}
    assert replies[0]["capabilities"]["textDocumentSync"]["change"] == 2
    assert "i32" in replies[2]["contents"]["value"]
    assert replies[3] is None
    assert replies[4] == replies[5] == replies[6] and replies[4]["uri"] == module.as_uri()
    assert stderr.count(b"one analysis only") == 1, stderr

    process = subprocess.Popen(
        [server, "--stdio"], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        process.stdin.write(b"".join([
            message("initialize", {"rootUri": root.as_uri()}, 0),
            opened(uri, text),
            lookup("definition", uri, 1, 1, column),
        ]))
        process.stdin.flush()
        seen = []
        while not any(event.get("id") == 1 for event in seen):
            header = process.stdout.readline()
            assert header.startswith(b"Content-Length: "), header
            assert process.stdout.readline() == b"\r\n"
            seen.append(json.loads(process.stdout.read(int(header.split(b": ")[1]))))
        assert seen[-1]["result"]["range"]["start"]["line"] == 0
        module.write_text("\n\ncompute :: fn() i32 { 3 }\n")
        rest, errors = process.communicate(b"".join([
            message("workspace/didChangeWatchedFiles", {"changes": [
                {"uri": module.as_uri(), "type": 2},
            ]}),
            lookup("definition", uri, 2, 1, column),
            message("shutdown", request=3),
            message("exit"),
        ]), timeout=20)
        assert process.returncode == 0, errors
        result = next(event["result"] for event in messages(rest) if event.get("id") == 2)
        assert result["range"]["start"]["line"] == 2, result
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def import_overlay(server, root):
    app = root / "overlay_app.a"
    direct = root / "overlay_dep.a"
    nested = root / "overlay_dep" / "overlay_dep.a"
    nested.parent.mkdir()
    nested.write_text("answer :: 42\n")
    text = 'dep :: import("./overlay_dep")\nmain :: fn() i32 { dep.answer }\n'
    uri = app.as_uri()
    direct_uri = direct.as_uri()
    column = text.splitlines()[1].index("answer")
    events, _ = run(server, root, [
        message("initialize", {"rootUri": root.as_uri()}, 0),
        opened(uri, text),
        lookup("definition", uri, 1, 1, column),
        opened(direct_uri, "\nanswer :: 43\n"),
        lookup("definition", uri, 2, 1, column),
        changed(direct_uri, 2, "\n\nanswer :: 44\n"),
        lookup("definition", uri, 3, 1, column),
        message("textDocument/didClose", {"textDocument": {"uri": direct_uri}}),
        lookup("definition", uri, 4, 1, column),
        message("shutdown", request=5),
        message("exit"),
    ])
    results = {event["id"]: event["result"] for event in events if "id" in event}
    for request, target, line in [(1, nested.as_uri(), 0), (2, direct_uri, 1), (3, direct_uri, 2)]:
        assert results[request]["uri"] == target, results[request]
        assert results[request]["range"]["start"]["line"] == line, results[request]
    assert results[4] == results[1]


def generic_hover(server, root):
    source = root / "types.a"
    uri = source.as_uri()
    text = """Box :: fn(T type, N u64) type {
    struct { value T }
}

main :: fn() i32 {
    values := List(i32).new(alloc.os_handle())
    nested := List(List(i32)).new(alloc.os_handle())
    flags := List(bool).new(alloc.os_handle())
    box: Box(i32, 4096) = .{ value: 0 }
    .(label, .[first, _]) := .("ok", [2]u8.[1, 2])
    Box(i32, 4096).{value} := box
    for .(entry, _) in .[.(true, 1)] { print(entry) }
    print(first)
    flags.push(true)
    values.destroy()
    nested.destroy()
    flags.destroy()
    0
}
"""
    source.write_text(text, encoding="utf-8")
    requests = [message("initialize", {"rootUri": root.as_uri()}, 0), message("initialized"), opened(uri, text)]
    expected = {"values": "List(i32)", "nested": "List(List(i32))", "flags": "List(bool)", "box": "Box(i32, 4096)"}
    lines = text.splitlines()
    for name in expected:
        line = next(index for index, line in enumerate(lines) if line.startswith(f"    {name} ") or line.startswith(f"    {name}:"))
        requests.append(lookup("hover", uri, name, line, lines[line].index(name)))
    bindings = {"label": "Str", "first": "u8", "value": "i32", "entry": "bool"}
    for name in bindings:
        line = next(i for i, row in enumerate(lines) if name in row and row.startswith(("    .(", "    Box(", "    for .(")))
        requests.append(lookup("hover", uri, name, line, lines[line].index(name)))
    expected.update(bindings)
    use = lines.index("    print(first)")
    requests.append(lookup("definition", uri, "binding", use, lines[use].index("first")))
    requests.extend([message("shutdown", request=1), message("exit")])
    events, _ = run(server, root, requests)
    for event in events:
        if event.get("method") == "textDocument/publishDiagnostics":
            assert not event["params"]["diagnostics"], event
    definition = next(event["result"] for event in events if event.get("id") == "binding")
    site = next(i for i, row in enumerate(lines) if row.startswith("    .(label"))
    assert definition["range"]["start"] == {"line": site, "character": lines[site].index("first")}, definition
    replies = {event["id"]: event["result"] for event in events if event.get("id") in expected}
    assert replies.keys() == expected.keys(), replies
    for name, spelling in expected.items():
        assert replies[name] == {"contents": {"kind": "plaintext", "value": spelling}}, (name, replies[name])


def completions(server, compiler, root):
    workspace = root / "workspace"
    workspace.mkdir()
    app = workspace / "main.a"
    uri = app.as_uri()
    (workspace / "first.a").write_text("print :: fn() i32 { 1 }\n", encoding="utf-8")
    second = workspace / "second.a"
    second.write_text("print :: fn() i32 { 2 }\n", encoding="utf-8")
    fmt = workspace / "fmt"
    fmt.mkdir()
    (fmt / "fmt.a").write_text("format :: fn() i32 { 0 }\n", encoding="utf-8")
    base = """lib :: import("./first")
Mode :: enum { hot, cold }
Data :: struct {
    count i32
    limit :: 10
    read :: fn(self &Self) i32 { self.count }
    make :: fn() Self { .{ count: 0 } }
}
run :: fn(parameter i32) i32 {
    data := Data.make()
    nearby: i32 = 1
    { hidden := 2, hidden }
    { nearby: bool = true, FRAGMENT }
    future := 3
    parameter + nearby + future
}
"""
    cases = [
        ("|", "scope"),
        ("near|ZZ", "shadow"),
        ("data.|", "members"),
        ("data.re|mainder", "field_edit"),
        ("Data.|", "static"),
        ("selected: Mode = .|", "context_enum"),
        ("built: Data = .|", "context_factory"),
        ("match Mode.hot { .| {}, else {} }", "context_pattern"),
        ("lib.|", "module"),
        ("pri|", "imports"),
        ("fm|", "package"),
        ("fmt.for|", "missing_module"),
        ("st|", "stdlib"),
        ("onl|", "overlay"),
        ('"data.|"', "string"),
        ("0 -- data.|", "comment"),
    ]
    requests = [
        message("initialize", {"rootUri": workspace.as_uri()}, 0), message("initialized"),
        opened(uri, base.replace("FRAGMENT", "0")),
        opened(second.as_uri(), "print :: fn() i32 { 2 }\nonly_in_buffer :: fn() i32 { 3 }\n"),
    ]
    for index, (fragment, name) in enumerate(cases, 2):
        line = next(index for index, line in enumerate(base.splitlines()) if "FRAGMENT" in line)
        column = base.splitlines()[line].index("FRAGMENT") + fragment.index("|")
        requests.extend([
            changed(uri, index, base.replace("FRAGMENT", fragment.replace("|", ""))),
            lookup("completion", uri, name, line, column),
        ])
    requests.extend([message("shutdown", request=1), message("exit")])
    events, _ = run(server, workspace, requests)
    replies = {event["id"]: event["result"] for event in events if isinstance(event.get("id"), str)}
    assert replies.keys() == {name for _, name in cases}, replies
    assert "." in next(event for event in events if event.get("id") == 0)["result"]["capabilities"]["completionProvider"]["triggerCharacters"]
    items = {name: value["items"] for name, value in replies.items()}
    labels = {name: {item["label"] for item in values} for name, values in items.items()}
    assert {"parameter", "nearby", "data", "Data", "lib", "print"} <= labels["scope"], labels["scope"]
    assert {"hidden", "future"}.isdisjoint(labels["scope"]), labels["scope"]
    assert [item["detail"] for item in items["shadow"]] == ["bool"], items["shadow"]
    assert labels["members"] == {"count", "read"}, items["members"]
    assert labels["static"] == {"make", "read", "limit"}, items["static"]
    assert labels["context_enum"] == {"hot", "cold"}, items["context_enum"]
    assert labels["context_factory"] == labels["static"], items["context_factory"]
    assert labels["context_pattern"] == labels["context_enum"], items["context_pattern"]
    assert labels["module"] == {"print"}, items["module"]
    assert labels["overlay"] == {"only_in_buffer"}, items["overlay"]
    assert not items["string"] and not items["comment"]
    edit = items["field_edit"][0]["textEdit"]
    assert edit["newText"] == "read" and edit["range"]["end"]["character"] - edit["range"]["start"]["character"] == len("remainder"), edit

    prints = [item for item in items["imports"] if item["label"] == "print"]
    assert len(prints) == 3, prints
    assert sum("additionalTextEdits" not in item for item in prints) == 1, prints
    assert {item["detail"] for item in prints if "additionalTextEdits" in item} == {"first", "second"}, prints
    choices = [
        (next(item for item in prints if item["detail"] == "second"), 'print :: import("second").print\n', "print()"),
        (next(item for item in items["package"] if item["label"] == "fmt" and item["detail"] == "fmt"), 'fmt :: import("fmt")\n', "fmt.format()"),
        (next(item for item in items["missing_module"] if item["label"] == "format" and item["detail"] == "fmt"), 'fmt :: import("fmt")\n', "fmt.format()"),
        (next(item for item in items["stdlib"] if item["label"] == "std"), 'std :: import("std")\n', "0"),
    ]
    for item, expected, expr in choices:
        assert item["additionalTextEdits"] == [
            {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}}, "newText": expected},
        ], item
        app.write_text(expected + f"main :: fn() i32 {{ {expr} }}\n", encoding="utf-8")
        result = subprocess.run(
            [compiler, "b", str(app), str(workspace / "app.c")],
            cwd=workspace, capture_output=True, text=True, timeout=20,
        )
        assert result.returncode == 0, (expected, result.stderr)


def pods_and_visibility(server, root):
    repo_root = Path(__file__).resolve().parent.parent
    core_test = repo_root / "pods" / "core" / "tests" / "test_math.a"
    core_text = core_test.read_text(encoding="utf-8")
    core_uri = core_test.as_uri()
    suite_line = next(i for i, line in enumerate(core_text.splitlines()) if "Suite ::" in line)
    suite_col = core_text.splitlines()[suite_line].index("Suite")
    for ws_root in (repo_root, repo_root / "pods" / "core"):
        events, _ = run(server, ws_root, [
            message("initialize", {"rootUri": ws_root.as_uri()}, 0),
            message("initialized"),
            opened(core_uri, core_text),
            lookup("definition", core_uri, 1, suite_line, suite_col),
            message("shutdown", request=2),
            message("exit"),
        ])
        diags = [
            item["params"]["diagnostics"]
            for item in events
            if item.get("method") == "textDocument/publishDiagnostics"
            and item["params"]["uri"] == core_uri
        ]
        assert diags and not diags[-1], (ws_root, diags)
        defn = next(event["result"] for event in events if event.get("id") == 1)
        assert defn and defn["uri"].endswith("/pods/test/suite.a"), defn

    lexer_file = repo_root / "compiler" / "lexer.a"
    lexer_text = lexer_file.read_text(encoding="utf-8")
    lexer_uri = lexer_file.as_uri()
    lex_events, _ = run(server, repo_root, [
        message("initialize", {"rootUri": repo_root.as_uri()}, 0),
        message("initialized"),
        opened(lexer_uri, lexer_text),
        message("shutdown", request=1),
        message("exit"),
    ])
    lex_diags = [
        item["params"]["diagnostics"]
        for item in lex_events
        if item.get("method") == "textDocument/publishDiagnostics"
        and item["params"]["uri"] == lexer_uri
    ]
    assert lex_diags and not lex_diags[-1], lex_diags

    thread_file = repo_root / "pods" / "std" / "thread.a"
    thread_text = thread_file.read_text(encoding="utf-8")
    thread_uri = thread_file.as_uri()
    for ws_root in (repo_root, repo_root / "pods" / "std"):
        thread_events, _ = run(server, ws_root, [
            message("initialize", {"rootUri": ws_root.as_uri()}, 0),
            message("initialized"),
            opened(thread_uri, thread_text),
            changed(thread_uri, 2, thread_text + "\nprobe_visibility :: fn() i32 { 1 }\n"),
            message("shutdown", request=1),
            message("exit"),
        ])
        thread_diags = [
            item["params"]["diagnostics"]
            for item in thread_events
            if item.get("method") == "textDocument/publishDiagnostics"
            and item["params"]["uri"] == thread_uri
        ]
        assert thread_diags and not thread_diags[-1], (ws_root, thread_diags)

    project = root / "pod_project"
    app_dir = project / "app"
    dep_dir = project / "deps" / "mylib"
    vendor_dir = app_dir / ".abyss" / "sonar" / "vendor"
    vendored_dir = vendor_dir / "vpod"
    for d in (app_dir, dep_dir, vendored_dir):
        d.mkdir(parents=True)

    (dep_dir / "pod.json").write_text(json.dumps({
        "name": "mylib",
        "version": "0.1.0",
        "entry": "lib.a",
        "dependencies": {},
    }), encoding="utf-8")
    (dep_dir / "internal.a").write_text(
        "Secret :: struct { hidden i32 }\n"
        "secret_helper :: fn() i32 { 7 }\n",
        encoding="utf-8",
    )
    (dep_dir / "box.a").write_text(
        'internal :: import("./internal")\n'
        "Box :: struct {\n"
        "    visible i32\n"
        "    secret internal.Secret\n"
        "    make :: fn(v i32) Self { .{ visible: v, secret: .{ hidden: 0 } } }\n"
        "    get :: fn(self &Self) i32 { self.visible }\n"
        "}\n",
        encoding="utf-8",
    )
    (dep_dir / "lib.a").write_text(
        'Box :: import("./box").Box\n'
        "public_fn :: fn() i32 { 1 }\n",
        encoding="utf-8",
    )
    (vendored_dir / "pod.json").write_text(json.dumps({
        "name": "vpod",
        "version": "0.1.0",
        "entry": "entry.a",
        "dependencies": {},
    }), encoding="utf-8")
    (vendored_dir / "entry.a").write_text("vendored_val :: 9\n", encoding="utf-8")
    (vendor_dir / "vendor.json").write_text(json.dumps({
        "pods": [{"name": "vpod", "version": "0.1.0"}],
    }), encoding="utf-8")
    (app_dir / "pod.json").write_text(json.dumps({
        "name": "app",
        "version": "0.1.0",
        "entry": "main.a",
        "dependencies": {
            "mylib": {"path": "../deps/mylib"},
            "vpod": {"version": "0.1.0"},
        },
    }), encoding="utf-8")

    app_file = app_dir / "main.a"
    app_uri = app_file.as_uri()
    secret_file = dep_dir / "internal.a"
    base = (
        'mylib :: import("mylib")\n'
        'vpod :: import("vpod")\n'
        "main :: fn() i32 {\n"
        "    box := mylib.Box.make(1)\n"
        "    FRAGMENT\n"
        "}\n"
    )
    cases = [
        ("box.|", "box_members"),
        ("mylib.|", "mylib_members"),
        ("secret_h|", "no_private_catalog"),
        ("internal.|", "no_private_namespace"),
        ("collections|", "no_std_internal"),
        ("math_bits|", "no_core_internal"),
        ("vpod.|", "vendored_members"),
    ]
    requests = [
        message("initialize", {"rootUri": app_dir.as_uri()}, 0),
        message("initialized"),
        opened(secret_file.as_uri(), secret_file.read_text(encoding="utf-8")),
        opened(app_uri, base.replace("FRAGMENT", "0")),
    ]
    for index, (fragment, name) in enumerate(cases, 2):
        line = next(i for i, row in enumerate(base.splitlines()) if "FRAGMENT" in row)
        col = base.splitlines()[line].index("FRAGMENT") + fragment.index("|")
        requests.extend([
            changed(app_uri, index, base.replace("FRAGMENT", fragment.replace("|", ""))),
            lookup("completion", app_uri, name, line, col),
        ])
    requests.extend([
        changed(app_uri, 20, base.replace("FRAGMENT", "box.visible + vpod.vendored_val + mylib.public_fn()")),
        message("shutdown", request=1),
        message("exit"),
    ])
    events, _ = run(server, app_dir, requests)
    diags = [
        item["params"]["diagnostics"]
        for item in events
        if item.get("method") == "textDocument/publishDiagnostics"
        and item["params"]["uri"] == app_uri
    ]
    assert diags and not diags[-1], diags
    replies = {event["id"]: event["result"] for event in events if isinstance(event.get("id"), str)}
    labels = {name: {item["label"] for item in value["items"]} for name, value in replies.items()}
    assert labels["box_members"] == {"visible", "get"}, labels["box_members"]
    assert "public_fn" in labels["mylib_members"] and "Box" in labels["mylib_members"], labels["mylib_members"]
    assert "internal" not in labels["mylib_members"], labels["mylib_members"]
    assert "secret_helper" not in labels["no_private_catalog"], labels["no_private_catalog"]
    assert "secret_helper" not in labels["no_private_namespace"], labels["no_private_namespace"]
    assert "collections" not in labels["no_std_internal"], labels["no_std_internal"]
    assert "vendored_val" in labels["vendored_members"], labels["vendored_members"]

    clean_app = app_dir / "clean.a"
    clean_uri = clean_app.as_uri()
    std_case = "main :: fn() i32 {\n    FRAGMENT\n}\n"
    std_cases = [
        ("std.|", "std_entry"),
        ("map_in|", "no_std_map_internal"),
    ]
    std_reqs = [
        message("initialize", {"rootUri": app_dir.as_uri()}, 0),
        message("initialized"),
        opened(clean_uri, std_case.replace("FRAGMENT", "0")),
    ]
    for index, (fragment, name) in enumerate(std_cases, 2):
        line = 1
        col = 4 + fragment.index("|")
        std_reqs.extend([
            changed(clean_uri, index, std_case.replace("FRAGMENT", fragment.replace("|", ""))),
            lookup("completion", clean_uri, name, line, col),
        ])
    std_reqs.extend([message("shutdown", request=1), message("exit")])
    std_events, _ = run(server, app_dir, std_reqs)
    std_replies = {event["id"]: event["result"] for event in std_events if isinstance(event.get("id"), str)}
    for name, value in std_replies.items():
        for item in value["items"]:
            assert not item["detail"].startswith("std/"), (name, item)
            assert not item["detail"].startswith("core/"), (name, item)


def compiler_completions(server, root):
    app = root / "services.a"
    uri = app.as_uri()
    base = "main :: fn() i32 {\n    FRAGMENT\n}\n"
    cases = [
        ("|", "prelude"),
        ("compiler.|", "services"),
        ("info(u32).|", "properties"),
        ("d :: info(u32), d.|", "descriptor"),
        ("d := info(u32), d.|", "runtime"),
        ('"inf|"', "in_string"),
        ("0 -- inf|", "in_comment"),
    ]
    requests = [
        message("initialize", {"rootUri": root.as_uri()}, 0),
        message("initialized"),
        opened(uri, base.replace("FRAGMENT", "0")),
    ]
    for index, (fragment, name) in enumerate(cases, 2):
        col = 4 + fragment.index("|")
        requests.extend([
            changed(uri, index, base.replace("FRAGMENT", fragment.replace("|", ""))),
            lookup("completion", uri, name, 1, col),
        ])
    requests.extend([message("shutdown", request=1), message("exit")])
    events, _ = run(server, root, requests)
    init = next(event for event in events if event.get("id") == 0)["result"]
    assert "@" not in init["capabilities"]["completionProvider"]["triggerCharacters"], init
    replies = {event["id"]: event["result"] for event in events if isinstance(event.get("id"), str)}
    labels = {name: {item["label"] for item in value["items"]} for name, value in replies.items()}
    assert {"import", "info", "typeof", "memcpy", "trap", "source_location"} <= labels["prelude"], labels
    assert {"info", "int", "element_type", "import"} <= labels["services"], labels
    for name in ("properties", "descriptor"):
        assert {"name", "size", "kind", "bits", "type", "iter", "field"} <= labels[name], labels
    assert "size" in labels["runtime"] and "type" not in labels["runtime"], labels
    assert not labels["in_string"] and not labels["in_comment"], replies


def hover_doc_comments(server, root):
    app = root / "docs_hover.a"
    uri = app.as_uri()
    text = (
        'ascii :: import("std").ascii\n'
        "--- Adds two integers together.\n"
        "---\n"
        "--- Returns `a + b`.\n"
        "add :: fn(a, b i32) i32 { a + b }\n"
        "main :: fn() {\n"
        "    x := add(1, 2)\n"
        "    y := ascii.is_digit('5')\n"
        "    print(x)\n"
        "    print(y)\n"
        "}\n"
    )
    app.write_text(text, encoding="utf-8")
    lines = text.splitlines()
    add_line = next(i for i, row in enumerate(lines) if "x := add(" in row)
    digit_line = next(i for i, row in enumerate(lines) if "ascii.is_digit(" in row)
    events, _ = run(server, root, [
        message("initialize", {
            "rootUri": root.as_uri(),
            "capabilities": {"textDocument": {"hover": {"contentFormat": ["markdown", "plaintext"]}}},
        }, 0),
        message("initialized"),
        opened(uri, text),
        lookup("hover", uri, "add", add_line, lines[add_line].index("add")),
        lookup("hover", uri, "is_digit", digit_line, lines[digit_line].index("is_digit")),
        message("shutdown", request=1),
        message("exit"),
    ])
    replies = {event["id"]: event["result"] for event in events if isinstance(event.get("id"), str)}
    add_hover = replies["add"]["contents"]
    assert add_hover["kind"] == "markdown", add_hover
    assert "```abyss" in add_hover["value"], add_hover
    assert "Adds two integers together." in add_hover["value"], add_hover
    assert "Returns `a + b`." in add_hover["value"], add_hover
    digit_hover = replies["is_digit"]["contents"]
    assert digit_hover["kind"] == "markdown", digit_hover
    assert "decimal digit" in digit_hover["value"], digit_hover


def main(server, compiler):
    with tempfile.TemporaryDirectory(prefix="abyssls ") as tmp:
        root = Path(tmp)
        app, helper = root / "main.a", root / "helper ü.a"
        uri, dep_uri = app.as_uri(), helper.as_uri()
        helper.write_text("value :: fn() i32 { 1 }\n", encoding="utf-8")
        program = (
            'lib :: import("./helper ü")\r\n'
            'main :: fn() i32 { label := "😀", lib.value() }\r\n'
        )
        app.write_text(program, encoding="utf-8", newline="")
        column = len(program.splitlines()[1].split("value")[0].encode("utf-16-le")) // 2
        broken = "broken :: fn() { print(,) }\nmain :: fn() i32 { false }\n"
        app.write_text(broken, encoding="utf-8")
        command = subprocess.run(
            [compiler, "b", str(app), str(root / "bad.c")], cwd=root,
            env={**os.environ, "NO_COLOR": "1"}, capture_output=True, text=True, timeout=20,
        )
        assert command.returncode == 1, command.stderr
        start = message("initialize", {
            "rootUri": root.as_uri(), "initializationOptions": {"unused": -1.25e-6},
        }, "initialize 😀")
        requests = [
            message("textDocument/documentSymbol", {}, -1),
            frame(b'{"jsonrpc":"2.0",}'),
            start,
            message("initialized"),
            opened(uri, broken),
            changed(uri, 2, program),
            lookup("definition", uri, 1, 1, column),
            lookup("hover", uri, 2, 1, column),
            lookup("definition", uri, 3, 1, 1000),
            message("textDocument/documentSymbol", {"textDocument": {"uri": uri}}, 4),
            opened(dep_uri, "\n\nvalue :: fn() i32 { 2 }\n"),
            lookup("definition", uri, 5, 1, column),
            changed(dep_uri, 2, "value :: fn() i32 { false }\n"),
            message("textDocument/didClose", {"textDocument": {"uri": dep_uri}}),
            lookup("definition", uri, 6, 1, column),
            changed(uri, 3, 'main :: fn() i32 { cmpt { print("compiler output"), 0 } }\n'),
            message("textDocument/didClose", {"textDocument": {"uri": uri}}),
            message("not/supported", {}, "unknown"),
            message("shutdown", request=7),
            message("exit"),
        ]
        events, stderr = run(server, root, requests)
        replies = {event["id"]: event for event in events if "id" in event}
        assert replies[-1]["error"]["code"] == -32002
        assert replies[None]["error"]["code"] == -32700
        assert replies["initialize 😀"]["result"]["capabilities"]["positionEncoding"] == "utf-16"
        for request, line in [(1, 0), (5, 2), (6, 0)]:
            result = replies[request]["result"]
            assert result["uri"] == dep_uri, result
            assert result["range"]["start"] == {"line": line, "character": 0}, result
        assert "i32" in replies[2]["result"]["contents"]["value"]
        assert replies[3]["result"] is None
        assert [item["name"] for item in replies[4]["result"]] == ["lib", "main"]
        assert replies["unknown"]["error"]["code"] == -32601
        assert replies[7]["result"] is None
        diagnostics = [event["params"] for event in events if event.get("method") == "textDocument/publishDiagnostics"]
        root_reports = [item for item in diagnostics if item["uri"] == uri]
        errors = root_reports[0]["diagnostics"]
        assert len(errors) == 2 and all(error["message"] in command.stderr for error in errors), errors
        assert all(not item["diagnostics"] for item in root_reports[1:]), root_reports
        assert "version" not in root_reports[-1]
        dep_reports = [item for item in diagnostics if item["uri"] == dep_uri]
        assert any(report["diagnostics"] for report in dep_reports)
        assert not dep_reports[-1]["diagnostics"]
        assert b"compiler output" in stderr, stderr
        run(server, root, [message("exit")], status=1)
        generic_hover(server, root)
        completions(server, compiler, root)
        incremental(server, root)
        import_overlay(server, root)
        compiler_completions(server, root)
        pods_and_visibility(server, root)
        hover_doc_comments(server, root)


if __name__ == "__main__":
    main(*(str(Path(arg).resolve()) for arg in sys.argv[1:]))
