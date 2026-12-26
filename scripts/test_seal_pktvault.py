import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


root = Path(__file__).resolve().parents[1]
compiler, seal, folder = (Path(arg).resolve() for arg in sys.argv[1:])
contracts = root / "pods/seal/examples/pktvault"
cases = sorted(contracts.glob("*.spec.seal"))
assert len(cases) == 11


def command(*args):
    with tempfile.TemporaryFile() as output:
        start = time.monotonic()
        with subprocess.Popen([seal, *args, "--json"], stdout=output) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic() - start
        output.seek(0)
        data = json.load(output)
    assert child.returncode == 0 and data["ok"], (args, data.get("message"), data.get("hint"))
    assert data["mode"] == args[0] and data["method"] == "vcgen"
    assert data["goals"][0]["proved"] and data["contract"] == args[2].read_text().strip()
    print(f"{Path(args[1]).name} {args[0]} {data['symbol']} {elapsed:.3f}s "
          f"{usage.ru_maxrss / 1024:.1f} MiB {data['nodes']} nodes", flush=True)
    return data


def verify(image, spec, work):
    name = spec.name.split(".")[0]
    target = name if name.startswith("ring") else "pkt_" + name
    if name in ("encode", "validate"):
        target += "_header"
    original = image == folder / "pktvault"
    if original and name in ("ring_init", "route", "roundtrip", "checksum", "xor_mask"):
        cert = work / f"{name}.vc"
        result = command("prove", image, spec, "-o", cert)
        checked = command("check", image, spec, cert)
        assert checked["manifest"] == result["manifest"] and checked["calls"] == result["calls"]
    else:
        result = command("binary", image, spec)
    assert result["symbol"] == target
    for part in result["manifest"]:
        assert bytes.fromhex(part["bytes"]) in image.read_bytes()
    if name in ("reset_buffers", "checksum", "xor_mask", "find_byte"):
        assert result["manifest"][-1]["loops"] == 1
    if original and name in ("route", "roundtrip"):
        calls = [e["target"] for e in result["calls"] if e["kind"] == "summary"]
        expected = ["pkt_validate_header", "ring_push"] if name == "route" else [
            "pkt_encode_header", "pkt_validate_header"]
        assert calls == expected


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    for name in ("pktvault", "pktvault_gcc"):
        for spec in cases:
            verify(folder / name, spec, work)
    for level in ("-O2", "-O3"):
        obj = work / "native.o"
        native = work / f"native{level}"
        subprocess.run([compiler, "b", level, "--hosted", "--emit-obj", folder / "pktvault.a", obj], check=True)
        subprocess.run(["bash", root / "scripts/link_object.sh", obj, "-o", native], check=True)
        for spec in cases:
            verify(native, spec, work)
    source = work / "pktvault.c"
    subprocess.run([compiler, "b", "-O3", folder / "pktvault.a", source], check=True)
    for flags in ([], ["-fno-tree-vectorize"]):
        gcc = work / ("gcc-O3-scalar" if flags else "gcc-O3")
        subprocess.run(["gcc", "-O3", *flags, "-fcf-protection=none", "-no-pie", source,
                        "-o", gcc, "-lm", "-pthread"], check=True)
        for spec in cases:
            if not flags and spec.name.split(".")[0] in ("reset_buffers", "xor_mask"):
                proc = subprocess.run([seal, "binary", gcc, spec, "--json"], capture_output=True)
                reply = json.loads(proc.stdout)
                if proc.returncode:
                    assert proc.returncode == 1 and reply["code"] == "S503", reply
                    print(f"{gcc.name} {spec.name} unsupported: {reply['message']}", flush=True)
                else:
                    assert reply["ok"] and reply["goals"][0]["proved"]
                    print(f"{gcc.name} {spec.name} verified", flush=True)
                continue
            verify(gcc, spec, work)
