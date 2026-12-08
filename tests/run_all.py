#!/usr/bin/env python3
"""Run the whole test suite: build check, data checks, change report.

    python3 tests/run_all.py
    python3 tests/run_all.py --base origin/master --report change-report.md

Set RGBDS=/path/to/rgbds/ if rgbds 1.0.4 isn't on your PATH (same as make).
Exit code 0 means everything passed.
"""

import argparse
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def run(title, cmd):
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}", flush=True)
    code = subprocess.run([sys.executable, *cmd]).returncode
    return title, code == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", help="git ref of original Crystal (default origin/master)")
    ap.add_argument("--report", default="change-report.md", help="where to save the change report")
    ap.add_argument("--patch-out", help="where to save the BPS patch")
    a = ap.parse_args()
    base = ["--base", a.base] if a.base else []

    results = []
    results.append(run("Build check (tests/build/check_build.py)",
                       [str(TESTS / "build" / "check_build.py"), *base,
                        *(["--patch-out", a.patch_out] if a.patch_out else [])]))
    results.append(run("Data checks (tests/data/check_data.py)",
                       [str(TESTS / "data" / "check_data.py"), "--no-build"]))
    results.append(run("Change report (tests/report/change_report.py)",
                       [str(TESTS / "report" / "change_report.py"), "--no-build", *base, "-o", a.report]))
    # Other suites (e.g. emulator tests) add a line here; see tests/README.md.
    for extra in sorted(TESTS.glob("*/run_suite.py")):
        results.append(run(f"{extra.parent.name} ({extra.relative_to(TESTS.parent)})", [str(extra)]))

    print(f"\n{'=' * 70}\nSummary\n{'=' * 70}")
    for title, ok in results:
        print(f"{'PASS' if ok else 'FAIL'}  {title}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
