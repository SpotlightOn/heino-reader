"""Diff coverage check matching Codecov's patch status.

Run from the repository root (or anywhere — paths resolve to the repo)::

    uv run python scripts/check_diff_coverage.py

By default it runs pytest with coverage and writes ``coverage.xml`` (same
flags as CI). Pass ``--skip-tests`` to reuse an existing ``coverage.xml``.
It compares the working tree (committed and uncommitted changes) against
the merge-base with ``--base`` (default ``origin/main``), counts only
executable changed lines like Codecov's "diff hit", prints uncovered
lines and exits 1 below ``--min`` (default: 97.88, the current target).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def added_lines(base_ref: str) -> dict[str, set[int]]:
    merge_base = subprocess.check_output(
        ["git", "merge-base", base_ref, "HEAD"], cwd=REPO_ROOT, text=True
    ).strip()
    diff = subprocess.check_output(
        ["git", "diff", merge_base, "--"], cwd=REPO_ROOT, text=True
    )
    result: dict[str, set[int]] = {}
    current: str | None = None
    line_no = 0
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            result.setdefault(current, set())
        elif line.startswith("+++ "):
            current = None
        elif line.startswith("@@"):
            match = re.search(r"\+(\d+)", line)
            if match:
                line_no = int(match.group(1))
        elif line.startswith("+") and not line.startswith("+++"):
            if current is not None:
                result[current].add(line_no)
            line_no += 1
        elif not line.startswith("-"):
            line_no += 1
    return result


def measured_lines(xml_path: Path) -> dict[str, tuple[set[int], set[int]]]:
    root = ET.parse(xml_path).getroot()
    source_el = root.find("./sources/source")
    source_dir = Path(source_el.text) if source_el is not None else REPO_ROOT
    measured: dict[str, tuple[set[int], set[int]]] = {}
    for cls in root.findall(".//class"):
        full_path = (source_dir / cls.attrib["filename"]).resolve()
        try:
            rel = full_path.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            continue
        all_lines: set[int] = set()
        hit_lines: set[int] = set()
        for line_el in cls.findall("./lines/line"):
            number = int(line_el.attrib["number"])
            all_lines.add(number)
            if int(line_el.attrib["hits"]) > 0:
                hit_lines.add(number)
        measured[rel] = (all_lines, hit_lines)
    return measured


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--min", type=float, default=97.88)
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--xml", type=Path, default=REPO_ROOT / "coverage.xml")
    args = parser.parse_args(argv)

    if not args.skip_tests:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--no-qt-log",
                "--cov",
                "--cov-report=term-missing",
                f"--cov-report=xml:{args.xml}",
            ],
            cwd=REPO_ROOT,
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode

    added = added_lines(args.base)
    measured = measured_lines(args.xml)

    total = 0
    hit = 0
    for path in sorted(added):
        all_lines, hit_lines = measured.get(path, (set(), set()))
        changed_exec = added[path] & all_lines
        if not changed_exec:
            continue
        missed = sorted(changed_exec - hit_lines)
        total += len(changed_exec)
        hit += len(changed_exec) - len(missed)
        if missed:
            joined = ", ".join(str(n) for n in missed)
            print(f"{path}: uncovered changed lines: {joined}")

    pct = 100.0 * hit / total if total else 100.0
    ok = pct + 1e-9 >= args.min
    print(
        f"Diff coverage: {hit}/{total} ({pct:.2f}%), "
        f"target {args.min:.2f}% -> {'OK' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
