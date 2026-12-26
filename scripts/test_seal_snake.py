import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


root = Path(__file__).resolve().parents[1]
compiler, seal, folder = (Path(arg).resolve() for arg in sys.argv[1:])
contracts = root / "pods/seal/examples/snake"
proof = folder / "proof.seal"


def verify(image, spec):
    with tempfile.TemporaryFile() as output:
        start = time.monotonic()
        with subprocess.Popen([seal, "binary", image, spec, proof, "--json"], stdout=output) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic() - start
        output.seek(0)
        data = json.load(output)
    assert child.returncode == 0 and data["ok"], data
    assert data["contract"] == spec.read_text().strip()
    assert data["goals"][0]["proved"] and data["method"] == "vcgen"
    symbol = "snake_" + spec.name.removesuffix(".spec.seal")
    assert data["symbol"] == symbol
    binary = image.read_bytes()
    for part in data["manifest"]:
        assert bytes.fromhex(part["bytes"]) in binary
    item = data["manifest"][-1]
    if symbol in ("snake_body_clear", "snake_body_hit"):
        assert item["loops"] == 1
    if symbol in ("snake_init", "snake_step_core"):
        assert item["instructions"] < 500 and item["joins"] > 0
    if symbol == "snake_step_core":
        targets = {edge["target"] for edge in data["calls"] if edge["kind"] == "summary"}
        assert {"snake_turn", "snake_hit_wall"} <= targets
        if image.name == "native-O0":
            assert {"snake_rng_next", "snake_food_coord"} <= targets
    print(f'{image.name} {symbol} {elapsed:.3f}s {usage.ru_maxrss / 1024:.1f} MiB '
          f'{item["instructions"]} instructions {item["joins"]} joins {data["nodes"]} nodes')


for name in ("init", "hit_wall", "step_core"):
    verify(folder / "snake", folder / f"{name}.spec.seal")


with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    images = [folder / "snake"]
    for level in ("-O0", "-O2"):
        obj = work / "snake.o"
        image = work / f"native{level}"
        subprocess.run([compiler, "b", level, "--hosted", "--emit-obj", folder / "snake.a", obj], check=True)
        subprocess.run(["bash", root / "scripts/link_object.sh", obj, "-o", image], check=True)
        images.append(image)
        for name in ("init", "hit_wall", "step_core"):
            verify(image, folder / f"{name}.spec.seal")
    source, gcc = work / "snake.c", work / "gcc-O2"
    subprocess.run([compiler, "b", "-O2", folder / "snake.a", source], check=True)
    subprocess.run(["gcc", "-O2", "-fno-tree-loop-distribute-patterns", "-fcf-protection=none",
                    "-no-pie", source, "-o", gcc, "-lm", "-pthread"], check=True)
    verify(gcc, folder / "hit_wall.spec.seal")
    images.append(gcc)
    for name in ("body_clear", "body_hit"):
        for image in images:
            verify(image, contracts / f"{name}.spec.seal")
