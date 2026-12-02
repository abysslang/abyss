import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from repo_history import HISTORY, ROOT, write_json


SECTIONS = ("Compiler", "Pods", "Tests", "Tooling", "Docs", "Other")
SOURCE_SUFFIXES = {".a", ".awk", ".c", ".h", ".js", ".mjs", ".ps1", ".py", ".sh"}
METRICS = ("files", "lines", "nonblank", "bytes")


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    if result.returncode:
        raise RuntimeError(os.fsdecode(result.stderr).strip())
    return result.stdout


def section_for(path):
    if path.suffix.lower() == ".md":
        return "Docs"
    if path.suffix.lower() not in SOURCE_SUFFIXES and path != Path("abyss"):
        return None
    return {
        "compiler": "Compiler", "pods": "Pods", "tests": "Tests",
        "scripts": "Tooling", "abyss": "Tooling",
    }.get(path.parts[0], "Other")


def snapshot():
    paths = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    sections = {section: dict.fromkeys(METRICS, 0) for section in SECTIONS}
    files = []
    for name in sorted(set(paths.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        section = section_for(path)
        source = ROOT / path
        if section is None or source.is_symlink() or not source.is_file():
            continue
        contents = source.read_bytes()
        lines = contents.splitlines()
        counts = {"lines": len(lines), "nonblank": sum(bool(line.strip()) for line in lines),
                  "bytes": len(contents)}
        files.append({"path": path.as_posix(), "section": section, **counts})
        sections[section]["files"] += 1
        for metric, count in counts.items():
            sections[section][metric] += count
    revision = os.fsdecode(git("rev-parse", "HEAD")).strip()
    branch = os.fsdecode(git("rev-parse", "--abbrev-ref", "HEAD")).strip()
    return {
        "schema": 1,
        "captured_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "revision": revision,
        "ref": f"{branch} {revision[:8]}",
        "sections": sections,
        "total": {metric: sum(row[metric] for row in sections.values()) for metric in METRICS},
        "files": files,
    }


def archive(directory, record):
    latest = max(directory.glob("????-??-??/*.json"), default=None)
    previous = json.loads(latest.read_text(encoding="utf-8")) if latest else None
    captured = datetime.datetime.fromisoformat(record["captured_at"])
    day = directory / captured.date().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    path = day / f"{captured:%H%M%S%f}-{uuid.uuid4().hex}.json"
    write_json(path, record)
    return path, previous


def display(record, previous, top):
    print(f"ABYSS REPOSITORY OVERVIEW  |  {record['ref']}")
    if previous:
        print(f"Compared with {previous['captured_at']} ({previous['ref']})")
    print()
    print(f"{'Section':<12} {'Files':>7} {'Lines':>10} {'Nonblank':>10} {'KiB':>9} {'Δ lines':>9}")
    rows = list(record["sections"].items()) + [("Total", record["total"])]
    for section, row in rows:
        old = previous and (previous["total"] if section == "Total" else previous["sections"].get(section))
        delta = f"{row['lines'] - old['lines']:+,}" if old else "-"
        print(f"{section:<12} {row['files']:>7,} {row['lines']:>10,} {row['nonblank']:>10,} "
              f"{row['bytes'] / 1024:>9,.1f} {delta:>9}")

    sources = (file for file in record["files"] if file["section"] != "Docs")
    largest = sorted(sources, key=lambda file: (-file["lines"], file["path"]))[:top]
    if largest:
        print("\nLARGEST SOURCE FILES  |  BY LINES")
        for file in largest:
            print(f"  {file['lines']:>7,} lines  {file['bytes'] / 1024:>7,.1f} KiB  {file['path']}")


def main():
    parser = argparse.ArgumentParser(description="Show repository size and archive a local snapshot.")
    parser.add_argument("--top", type=int, default=5, help="number of source files to rank (default: 5)")
    parser.add_argument("--records", type=Path, default=HISTORY / "overview",
                        help="snapshot directory (default: .history/overview)")
    args = parser.parse_args()
    if args.top < 0:
        parser.error("--top must be nonnegative")
    directory = (Path(os.environ.get("ABYSS_OVERVIEW_CWD", os.getcwd())) / args.records).resolve()
    record = snapshot()
    path, previous = archive(directory, record)
    display(record, previous, args.top)
    print(f"\nSnapshot: {path}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f"overview: {error}")
