#!/usr/bin/env python3
"""Build check.

1. The ROM builds with plain `make`.
2. Every ROM bank keeps a safe amount of free space. A bank fails if a change
   leaves it with less than --margin bytes free (default 64) and with less free
   space than original Crystal had; it gets a warning under --warn bytes
   (default 256). Banks that were already that full in original Crystal and
   didn't shrink are fine.
3. A BPS patch made from the ROM applies cleanly to a clean Crystal ROM (built
   from the base commit and checked against the known sha1) and gives back the
   exact same file.

Usage:
    python3 tests/build/check_build.py
    python3 tests/build/check_build.py --patch-out pokecrystal-mod.bps
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import bps  # noqa: E402
import pokedata  # noqa: E402


def bank_free_space(map_path):
    """{'ROM0': free, 'ROMX 1': free, ...} from an rgblink .map file."""
    free = {}
    bank = None
    for line in Path(map_path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(ROM0|ROMX) bank #(\d+):", line)
        if m:
            bank = "ROM0" if m.group(1) == "ROM0" else f"ROMX {int(m.group(2))}"
            free[bank] = 0  # a completely full bank has no EMPTY lines
            continue
        if re.match(r"^\S", line):
            bank = None  # a WRAM/SRAM/HRAM section or the summary
            continue
        if bank and line.strip() == "EMPTY":
            free[bank] = 0x4000  # a bank with nothing in it
            bank = None
            continue
        m = re.match(r"^\s+TOTAL EMPTY: \$([0-9a-fA-F]+) bytes?", line)
        if m and bank:
            free[bank] = int(m.group(1), 16)
            bank = None
    return free


def known_sha1(repo, rom_name):
    for line in (Path(repo) / "roms.sha1").read_text().splitlines():
        h, _, name = line.partition(" ")
        if name.lstrip("*").strip() == rom_name:
            return h
    return None


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=str(pokedata.REPO_ROOT))
    ap.add_argument("--base", help="git ref of original Crystal (default origin/master)")
    ap.add_argument("--margin", type=int, default=64, help="fail below this many free bytes in a bank that shrank")
    ap.add_argument("--warn", type=int, default=256, help="warn below this many free bytes in a bank that shrank")
    ap.add_argument("--patch-out", help="where to save the BPS patch (default: pokecrystal.bps in the repo)")
    a = ap.parse_args()
    repo = Path(a.repo)
    failures, warnings = [], []

    # 1. build
    ok, out = pokedata.run_make(repo)
    if not ok:
        sys.stdout.write(out[-4000:])
        print("\nFAIL: the ROM did not build")
        return 1
    rom = (repo / pokedata.ROM_NAME).read_bytes()
    print(f"PASS: ROM builds ({len(rom)} bytes, sha1 {sha1(rom)})")

    # clean Crystal: build the base commit
    base_ref = a.base or pokedata.default_base_ref(repo)
    base_commit = pokedata.base_ref_commit(repo, base_ref)
    base_tree = pokedata.build_ref(repo, base_commit)
    clean = (base_tree / pokedata.ROM_NAME).read_bytes()
    want = known_sha1(base_tree, pokedata.ROM_NAME)
    if want and sha1(clean) != want:
        failures.append(f"the base commit {base_commit[:10]} doesn't build original Crystal "
                        f"(sha1 {sha1(clean)}, expected {want}); can't check the patch")

    # 2. bank free space
    new_free = bank_free_space(repo / pokedata.MAP_NAME)
    old_free = bank_free_space(base_tree / pokedata.MAP_NAME)
    changed = []
    for bank, free in new_free.items():
        before = old_free.get(bank)
        if before is not None and before != free:
            changed.append((bank, before, free))
        shrank = before is None or free < before
        if shrank and free < a.margin:
            failures.append(f"{bank} has only {free} bytes free (was {before}); keep at least {a.margin}")
        elif shrank and free < a.warn:
            warnings.append(f"{bank} is down to {free} bytes free (was {before})")
    total_new = sum(new_free.values())
    total_old = sum(old_free.values())
    print(f"Free space: {total_new} bytes in {len(new_free)} banks "
          f"({total_new - total_old:+d} vs original Crystal); ROM0 has {new_free.get('ROM0')} bytes free")
    if changed:
        print("Banks whose free space changed:")
        for bank, before, free in changed:
            print(f"  {bank:9s} {before:6d} -> {free:6d} ({free - before:+d})")
    if not any(f.startswith(("ROM0", "ROMX")) for f in failures):
        print(f"PASS: every bank that shrank still has at least {a.margin} bytes free")

    # 3. patch
    if want and sha1(clean) == want:
        patch = bps.create(clean, rom)
        patch_path = Path(a.patch_out) if a.patch_out else repo / "pokecrystal.bps"
        patch_path.write_bytes(patch)
        try:
            rebuilt = bps.apply(patch_path.read_bytes(), clean)
        except bps.PatchError as e:
            failures.append(f"the patch doesn't apply to a clean Crystal ROM: {e}")
        else:
            if rebuilt != rom:
                failures.append("the patched clean ROM doesn't match the built ROM")
            else:
                print(f"PASS: patch {patch_path.name} ({len(patch)} bytes) applies to clean Crystal "
                      f"(sha1 {want[:10]}…) and rebuilds the same ROM")

    for w in warnings:
        print(f"WARN: {w}")
    if failures:
        print(f"\nFAIL: {len(failures)} problem(s):")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nPASS: build check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
