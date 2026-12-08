#!/usr/bin/env python3
"""Run the emulator mechanics tests against a built ROM.

    python3 tests/mechanics/run_suite.py                       # tests ./pokecrystal.gbc
    python3 tests/mechanics/run_suite.py --rom path/to/mod.gbc
    python3 tests/mechanics/run_suite.py --baseline-rom clean.gbc   # adds "nothing else changed" checks
    python3 tests/mechanics/run_suite.py -k status -x          # extra arguments go to pytest

The ROM's .sym file must sit next to it (`make` writes pokecrystal.sym).
Needs pyboy and pytest: pip install -r tests/mechanics/requirements.txt
Exit code 0 means every test passed.
"""
import argparse
import importlib.util
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def ensure_deps():
    missing = [m for m in ("pyboy", "pytest") if importlib.util.find_spec(m) is None]
    if not missing:
        return True
    req = os.path.join(HERE, "requirements.txt")
    if os.environ.get("CI"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", req], check=True)
        return True
    print(f"Missing {', '.join(missing)}. Install with: pip install -r {os.path.relpath(req)}")
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", default=os.path.join(REPO, "pokecrystal.gbc"))
    ap.add_argument("--sym")
    ap.add_argument("--baseline-rom")
    args, rest = ap.parse_known_args()
    if not ensure_deps():
        return 1
    if not os.path.exists(args.rom):
        print(f"ROM not found: {args.rom}. Build it with `make` first.")
        return 1
    cmd = [sys.executable, "-m", "pytest", HERE, "-q", "-c", os.path.join(HERE, "pytest.ini"),
           "--rootdir", HERE, "--rom", os.path.abspath(args.rom)]
    if args.sym:
        cmd += ["--sym", os.path.abspath(args.sym)]
    if args.baseline_rom:
        cmd += ["--baseline-rom", os.path.abspath(args.baseline_rom)]
    return subprocess.run(cmd + rest).returncode


if __name__ == "__main__":
    sys.exit(main())
