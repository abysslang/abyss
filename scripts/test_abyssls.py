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
        'dep :: @import("./inc_dep")\r\n'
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
    text = 'dep :: @import("./overlay_dep")\nmain :: fn() i32 { dep.answer }\n'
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
    values := Vec(i32).new()
    nested := Vec(Vec(i32)).new()
    flags := Vec(bool).new()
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
    expected = {"values": "Vec(i32)", "nested": "Vec(Vec(i32))", "flags": "Vec(bool)", "box": "Box(i32, 4096)"}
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
    base = """lib :: @import("./first")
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
        (next(item for item in prints if item["detail"] == "second"), 'print :: @import("second").print\n', "print()"),
        (next(item for item in items["package"] if item["label"] == "fmt" and item["detail"] == "fmt"), 'fmt :: @import("fmt")\n', "fmt.format()"),
        (next(item for item in items["missing_module"] if item["label"] == "format" and item["detail"] == "fmt"), 'fmt :: @import("fmt")\n', "fmt.format()"),
        (next(item for item in items["stdlib"] if item["label"] == "std"), 'std :: @import("std")\n', "0"),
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


def main(server, compiler):
    with tempfile.TemporaryDirectory(prefix="abyssls ") as tmp:
        root = Path(tmp)
        app, helper = root / "main.a", root / "helper ü.a"
        uri, dep_uri = app.as_uri(), helper.as_uri()
        helper.write_text("value :: fn() i32 { 1 }\n", encoding="utf-8")
        program = (
            'lib :: @import("./helper ü")\r\n'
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


if __name__ == "__main__":
    main(*(str(Path(arg).resolve()) for arg in sys.argv[1:]))
