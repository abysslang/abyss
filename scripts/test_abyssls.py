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


def generic_hover(server, root):
    source = root / "types.a"
    uri = source.as_uri()
    text = """Box :: fn(T type, N u64) type {
    struct { value T }
}

main :: fn() i32 {
    values := Vec(i32).new()
    nested := Vec(Vec(i32)).new()
    flags := Vec().new()
    box: Box(i32, 4096) = .{ value: 0 }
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
    requests.extend([message("shutdown", request=1), message("exit")])
    events, _ = run(server, root, requests)
    for event in events:
        if event.get("method") == "textDocument/publishDiagnostics":
            assert not event["params"]["diagnostics"], event
    replies = {event["id"]: event["result"] for event in events if event.get("id") in expected}
    assert replies.keys() == expected.keys(), replies
    for name, spelling in expected.items():
        assert replies[name] == {"contents": {"kind": "plaintext", "value": spelling}}, (name, replies[name])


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


if __name__ == "__main__":
    main(*(str(Path(arg).resolve()) for arg in sys.argv[1:]))
