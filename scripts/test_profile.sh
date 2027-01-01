#!/usr/bin/env bash
set -euo pipefail

compiler=$1
work=$2
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
mkdir -p "$work"

cat > "$work/value.a" <<'ABYSS'
value :: fn() i32 { 17 }
ABYSS
cat > "$work/main.a" <<'ABYSS'
other :: import("./value")
identity :: fn(value T: type) T { value }
offset :: fn() i32 { 5 }
answer_offset: i32 = 0

main :: fn() {
    value := cmpt { offset() }
    pair := identity(.(other.value(), value))
    print(pair.0 + pair.1 + answer_offset)
}
ABYSS
"$compiler" b "$work/main.a" "$work/plain.c"
"$compiler" b --profile=tsv "$work/main.a" "$work/detailed.c" 2>"$work/detailed.tsv"
"$compiler" b --profile=summary "$work/main.a" "$work/summary.c" 2>"$work/summary.tsv"
cmp "$work/plain.c" "$work/detailed.c"
cmp "$work/plain.c" "$work/summary.c"
[[ $("$compiler" r --profile=tsv "$work/main.a" 2>"$work/vm.tsv") == 22 ]]
"$compiler" b --profile "$work/main.a" "$work/human.c" 2>"$work/human.txt"
cmp "$work/plain.c" "$work/human.c"
rg -q '^Compile: .* ms .* lines/s' "$work/human.txt"
rg -q 'type checker and comptime' "$work/human.txt"
rg -q 'checking \(subset of type\)' "$work/human.txt"
rg -q 'inference \(subset of type\)' "$work/human.txt"
"$compiler" b --profile=summary "$root/compiler/main.a" "$work/compiler.c" 2>"$work/compiler.tsv"
"$compiler" b --profile=tsv "$root/compiler/main.a" "$work/sequential.c" 2>"$work/sequential.tsv"
cmp "$work/compiler.c" "$work/sequential.c"

if "$compiler" b --profile=unknown "$work/main.a" "$work/invalid.c" 2>"$work/invalid.txt"; then
    exit 1
fi
rg -qF -- 'invalid value for --profile (expected text|tsv|summary)' "$work/invalid.txt"

if [[ ${ABYSS_TEST_OBJECT:-false} == true ]]; then
    "$compiler" b --emit-obj --hosted "$work/main.a" "$work/plain.o"
    "$compiler" b --emit-obj --hosted --profile=tsv "$work/main.a" "$work/detailed.o" 2>"$work/elf.tsv"
    cmp "$work/plain.o" "$work/detailed.o"
fi
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    [[ $(jit_run "$compiler" --profile=tsv "$work/main.a" 2>"$work/jit.tsv") == 22 ]]
    [[ $(jit_run "$compiler" --profile=summary "$work/main.a" 2>"$work/jit-summary.tsv") == 22 ]]
fi

for level in 0 1 2 3; do
    "$compiler" b "-O$level" --profile=tsv "$work/main.a" "$work/level-$level.c" \
        2>"$work/level-$level.tsv"
    [[ $("$compiler" r "-O$level" "$work/main.a") == 22 ]]
    if [[ "${ABYSS_TEST_JIT}" == true ]]; then
        [[ $(jit_run "$compiler" "-O$level" --profile=tsv "$work/main.a" 2>"$work/jit-$level.tsv") == 22 ]]
    fi
done
if "$compiler" b -O4 "$work/main.a" "$work/invalid.c" 2>"$work/invalid.txt"; then
    exit 1
fi
rg -qF -- 'invalid value for -O (expected 0..3)' "$work/invalid.txt"

cat > "$work/clock.a" <<'ABYSS'
time :: import("std").time

main :: fn() i32 {
    if not time.supported() { ret 1 }
    start := time.Instant.now()
    end := time.Instant.try_now()
    if end.is_none() or end.unwrap().checked_duration_since(start).is_none() { ret 2 }
    if start.duration_since(start).as_nanos() != 0 { ret 3 }
    earlier: time.Instant = .{ ticks: 1 }
    later: time.Instant = .{ ticks: 3000000001 }
    if earlier.checked_duration_since(later).is_some() { ret 4 }
    if earlier.duration_since(later).as_nanos() != 0 { ret 5 }
    interval := later.duration_since(earlier)
    if interval.as_nanos() != 3000000000 or interval.as_millis() != 3000.0 or interval.as_secs() != 3.0 {
        ret 6
    }
    start.elapsed()
    0
}
ABYSS
"$compiler" b "$work/clock.a" "$work/clock.c"
"${CC:-cc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L "$work/clock.c" -o "$work/clock"
"$work/clock"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "$compiler" "$work/clock.a"
fi

PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root/scripts" python3 - "$work" <<'PY'
from pathlib import Path
import sys

from bench import parse_profile

work = Path(sys.argv[1])
human = (work / "human.txt").read_text()
first, groups = human.split("GROUP TOTALS  /  EXCLUSIVE TIME")
assert "\x1b" not in human and "Heap MiB" in first
for section in (first, groups):
    values = [float(line.split("|")[1]) for line in section.splitlines()
              if "|" in line and "%" in line]
    assert values and values == sorted(values, reverse=True)
profile = parse_profile((work / "detailed.tsv").read_text(), True)
summary = parse_profile((work / "summary.tsv").read_text(), False)
assert not summary["phases"]
assert summary["allocated_bytes"] == 0
assert profile["allocated_bytes"] > 0
for key in ("lines", "files", "source_bytes"):
    assert profile[key] == summary[key] and profile[key] > 0
assert profile["files"] >= 2
assert set(profile["phases"]) >= {
    "frontend/lex", "frontend/parse", "frontend/modules", "type/check",
    "type/check_synth", "type/check_globals",
    "type/infer_templates", "type/infer_apply", "type/infer_rebuild",
    "type/specialize", "comptime/air", "backend/lower",
    "backend/mem2reg", "backend/fold", "backend/dce", "backend/cfg", "backend/c99_body",
}
assert all(row["inclusive_ns"] >= row["self_ns"] for row in profile["phases"].values())
assert not any(name.startswith("type/unify_") for name in profile["phases"])
assert profile["phases"]["frontend/parse"]["allocated_bytes"] > 0
assert parse_profile("abyss-profile\t1\nsummary\t1\t1\t1\t1\t0\n", False)["compile_ns"] == 1
vm = parse_profile((work / "vm.tsv").read_text(), True)
assert set(vm["phases"]) >= {"backend/lower", "backend/functions", "comptime/air"}
assert not {"backend/c99", "backend/optimize"} & set(vm["phases"])
for level in range(4):
    phases = parse_profile((work / f"level-{level}.tsv").read_text(), True)["phases"]
    assert ("backend/optimize" in phases) == (level != 0)
    assert phases["comptime/air"]["spans"] == profile["phases"]["comptime/air"]["spans"]
elf = work / "elf.tsv"
if elf.exists():
    native = parse_profile(elf.read_text(), True)
    assert set(native["phases"]) >= {"backend/elf_body", "backend/regalloc", "backend/elf_write"}
    assert native["allocated_bytes"] > 0
jit = work / "jit.tsv"
if jit.exists():
    jit_default = parse_profile(jit.read_text(), True)
    summary = parse_profile((work / "jit-summary.tsv").read_text(), False)
    assert not summary["phases"]
    for key in ("lines", "files", "source_bytes"):
        assert jit_default[key] == summary[key] and summary[key] > 0
    for level in range(4):
        phases = parse_profile((work / f"jit-{level}.tsv").read_text(), True)["phases"]
        assert {"backend/jit_emit", "backend/jit_load", "comptime/air"} <= set(phases)
        assert ("backend/optimize" in phases) == (level != 0)
        assert not {"backend/elf_write", "backend/c99"} & set(phases)
    assert "backend/optimize" not in jit_default["phases"]
PY

for _ in 1 2; do
    python3 "$root/scripts/bench.py" "$work/main.a" --runs 2 --warmup 1 --profile-runs 1 \
        --compiler "$compiler" --records "$work/records" >"$work/bench.log"
done
if git -C "$root" rev-parse --verify HEAD >/dev/null 2>&1; then
    for _ in 1 2; do
        "$root/abyss" overview --top 1 --records "$work/overview" >"$work/overview.log"
    done
fi
if [[ ${ABYSS_TEST_OBJECT:-false} == true ]]; then
    python3 "$root/scripts/bench.py" "$work/main.a" --runs 2 --warmup 0 --profile-runs 0 --target elf \
        --compiler "$compiler" --records "$work/elf-records" >"$work/elf-bench.log"
    rg -q '^ELF link: ' "$work/elf-bench.log"
fi
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$root/scripts" python3 - "$work" <<'PY'
import json
from pathlib import Path
import sys

from bench import archive

work = Path(sys.argv[1])
records = work / "records"
overview = work / "overview"
if overview.exists():
    first, second = [json.loads(path.read_text()) for path in sorted(overview.glob("*/*.json"))]
    assert first["total"] == second["total"]
    assert second["total"]["lines"] == sum(row["lines"] for row in second["sections"].values())
    assert second["sections"]["Compiler"]["lines"] > 0
    assert any(row["path"] == "compiler/main.a" for row in second["files"])
    output = (work / "overview.log").read_text()
    largest = max(row["lines"] for row in second["files"] if row["section"] != "Docs")
    assert sum(" lines " in line and f"{largest:,}" in line for line in output.splitlines()) == 1
    assert f"Compared with {first['captured_at']}" in output
display = (work / "bench.log").read_text()
assert "\x1b" not in display
assert all(title in display for title in ("ABYSS BENCHMARK", "DETAILED PROFILE", "GROUP TOTALS"))
runs = [json.loads(path.read_text()) for path in records.glob("runs/*/*.json")]
assert len(runs) == 2 and len({row["run_id"] for row in runs}) == 2
daily = [json.loads(path.read_text()) for path in records.glob("????-??-??.json")]
for day in daily:
    scores = [row for row in runs if row["started_at"].startswith(day["date"])]
    best, = day["best"].values()
    assert best["run_id"] == min(scores, key=lambda row: row["statistics"]["compile_ns"]["mean"])["run_id"]
    assert (records / best["archive"]).is_file()
assert all(len(row["samples"]) == 2 and len(row["profile_samples"]) == 1 for row in runs)
assert "Workspace compiler/" in display and "serial optimization" in display
assert all(value > 0 for row in runs for value in row["compiler_footprint"].values())
for row in runs:
    assert len({sample["output_sha256"] for sample in row["samples"] + row["profile_samples"]}) == 1
assert all(row["statistics"]["allocated_bytes"]["mean"] > 0 for row in runs)
assert sum(len(row["comparisons"]) for row in runs) == (1 if len(daily) == 1 else 0)

history = work / "history"
workload = runs[0]["workload"]
for date, elapsed, identity in (
    ("2026-11-23", 100, workload),
    ("2026-11-24", 125, workload),
    ("2026-11-25", 80, workload),
    ("2026-11-26", 70, {**workload, "target": "elf"}),
    ("2026-11-27", 100, workload),
    ("2026-11-27", 100, workload),
):
    record = {
        "run_id": str(date) + "-" + str(len(list(history.glob("runs/*/*.json")))),
        "started_at": date,
        "workload": identity,
        "statistics": {"compile_ns": {"mean": elapsed}},
    }
    archive(history, record)
assert [(row["date"], row["time_change_percent"]) for row in record["comparisons"]] == [
    ("2026-11-27", 0), ("2026-11-25", 25), ("2026-11-24", -20),
]

elf_runs = list((work / "elf-records").glob("runs/*/*.json"))
if elf_runs:
    native, = [json.loads(path.read_text()) for path in elf_runs]
    assert all(sample["link_ns"] > 0 for sample in native["samples"])
    assert native["statistics"]["link_ns"]["mean"] > 0
PY
