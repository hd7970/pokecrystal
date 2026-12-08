#!/usr/bin/env python3
"""Data checks for the game's Pokémon, move, TM/HM and trainer tables.

Builds the ROM (make only rebuilds what changed), reads the tables out of it,
and lists every problem it finds. Exit code 0 means no new problems.

Problems that are already in original Crystal are listed in
tests/data/known_vanilla_issues.txt and don't fail the run; anything else does.

Usage:
    python3 tests/data/check_data.py            # build, check, list failures
    python3 tests/data/check_data.py --no-build # check the ROM already built
    python3 tests/data/check_data.py --show-known
    python3 tests/data/check_data.py --write-known  # refresh the vanilla list (run on master only)
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import pokedata  # noqa: E402
from legality import build_parents, learnable_moves  # noqa: E402

KNOWN_FILE = Path(__file__).with_name("known_vanilla_issues.txt")

VALID_GENDERS = {"GENDER_F0", "GENDER_F12_5", "GENDER_F25", "GENDER_F50",
                 "GENDER_F75", "GENDER_F100", "GENDER_UNKNOWN"}
MAX_PP = 40  # PP Ups add up to 60%; the PP byte keeps 6 bits, so 40 is the safe ceiling
TRAINER_TYPES_WITH_MOVES = {"TRAINERTYPE_MOVES", "TRAINERTYPE_ITEM_MOVES"}
TRAINER_TYPES_WITH_ITEM = {"TRAINERTYPE_ITEM", "TRAINERTYPE_ITEM_MOVES"}


def invalid(name):
    return isinstance(name, str) and name.startswith("INVALID_")


def check(data):
    """Yield (key, message) for every problem. The key is stable across runs
    so it can be listed in the known-issues file."""
    pokemon = data["pokemon"]
    moves = data["moves"]
    species = set(data["species"])
    move_names = set(data["move_list"])
    types = set(data["types"])
    items = set(data["item_ids"])
    nums = data["constants"]

    # ---------------- Moves
    if len(move_names) != nums["NUM_ATTACKS"]:
        yield ("moves:count", f"{len(move_names)} distinct move names for NUM_ATTACKS = {nums['NUM_ATTACKS']} (duplicate move IDs?)")
    for name, m in moves.items():
        where = f"move {name}"
        if invalid(name):
            yield (f"move:{name}:id", f"{where}: move id has no constant")
        if m["anim"] != m["id"]:
            yield (f"move:{name}:anim", f"{where}: animation {m['anim']} doesn't match move id {m['id']}")
        if invalid(m["effect"]):
            yield (f"move:{name}:effect", f"{where}: effect {m['effect']} is out of range")
        if m["type"] not in types and not (name == "CURSE" and m["type"] == "CURSE_TYPE"):
            yield (f"move:{name}:type", f"{where}: type {m['type']} isn't a real type")
        if not 1 <= m["pp"] <= MAX_PP:
            yield (f"move:{name}:pp", f"{where}: PP {m['pp']} is outside 1-{MAX_PP}")
        if m["power"] == 0 and m["effect"] == "EFFECT_NORMAL_HIT":
            yield (f"move:{name}:power", f"{where}: a plain damaging move with 0 power")
        if m["power"] > 0 and m["accuracy_raw"] == 0:
            yield (f"move:{name}:accuracy", f"{where}: damaging move with 0% accuracy")

    # ---------------- TMs, HMs, tutors
    seen = Counter(t["move"] for t in data["tmhm"])
    for t in data["tmhm"]:
        if t["move"] not in move_names:
            yield (f"tmhm:{t['slot']}:move", f"{t['slot']} teaches {t['move']}, which isn't a valid move")
        elif seen[t["move"]] > 1:
            yield (f"tmhm:{t['slot']}:duplicate", f"{t['slot']} teaches {t['move']}, which another TM/HM/tutor also teaches")
    if data["tmhm_terminator"] != 0:
        yield ("tmhm:terminator", "TMHMMoves table isn't followed by its 0 terminator (wrong length?)")
    tm_items = [n for n in items if n.startswith("TM_")]
    hm_items = [n for n in items if n.startswith("HM_")]
    if len(tm_items) != nums["NUM_TMS"] or len(hm_items) != nums["NUM_HMS"]:
        yield ("tmhm:items", f"{len(tm_items)} TM items / {len(hm_items)} HM items for NUM_TMS={nums['NUM_TMS']}, NUM_HMS={nums['NUM_HMS']}")

    # ---------------- Pokémon
    parents = build_parents(pokemon)
    for name, p in pokemon.items():
        where = f"{name}"
        if invalid(name):
            yield (f"mon:{name}:id", f"species id {p['id']} has no constant")
        if p["dex_no"] != p["id"]:
            yield (f"mon:{name}:dex", f"{where}: base data says #{p['dex_no']}, but its id is {p['id']} (base stats files out of order?)")
        for stat, v in p["stats"].items():
            if v == 0:
                yield (f"mon:{name}:stat:{stat}", f"{where}: base {stat} is 0")
        for t in p["types"]:
            if t not in types:
                yield (f"mon:{name}:type:{t}", f"{where}: type {t} isn't a real type")
        if p["catch_rate"] == 0:
            yield (f"mon:{name}:catch", f"{where}: catch rate is 0 (can't be caught)")
        for it in p["items"]:
            if invalid(it):
                yield (f"mon:{name}:item", f"{where}: wild held item {it} is not an item")
        if p["gender"] not in VALID_GENDERS:
            yield (f"mon:{name}:gender", f"{where}: gender ratio {p['gender']} is not a GENDER_* value")
        if invalid(p["growth"]):
            yield (f"mon:{name}:growth", f"{where}: {p['growth']}")
        for g in p["egg_groups"]:
            if invalid(g):
                yield (f"mon:{name}:egg_group", f"{where}: {g}")
        if p["tmhm_extra_bits"]:
            yield (f"mon:{name}:tmhm_bits", f"{where}: TM/HM bits set past the last TM/HM/tutor: {p['tmhm_extra_bits']}")

        # evolutions
        for e in p["evolutions"]:
            ev = f"{where} evolution into {e['into']}"
            if invalid(e["method"]):
                yield (f"mon:{name}:evo:method", f"{where}: evolution method {e['method']}")
                continue
            if e["into"] not in species:
                yield (f"mon:{name}:evo:{e['into']}", f"{ev}: target isn't a valid species")
            elif e["into"] == name:
                yield (f"mon:{name}:evo:self", f"{ev}: evolves into itself")
            if "level" in e and not 2 <= e["level"] <= 100:
                yield (f"mon:{name}:evo:{e['into']}:level", f"{ev}: level {e['level']} is outside 2-100")
            if e["method"] == "EVOLVE_ITEM" and (invalid(e["item"]) or e["item"] == "NO_ITEM"):
                yield (f"mon:{name}:evo:{e['into']}:item", f"{ev}: evolution item {e['item']} isn't an item")
            if e["method"] == "EVOLVE_TRADE" and invalid(e["item"]):
                yield (f"mon:{name}:evo:{e['into']}:item", f"{ev}: trade item {e['item']} isn't an item")
            for k in ("time", "condition"):
                if invalid(e.get(k)):
                    yield (f"mon:{name}:evo:{e['into']}:{k}", f"{ev}: {e[k]}")
        if len(parents[name]) > 1:
            yield (f"mon:{name}:evo:parents", f"{where}: evolves from more than one species: {sorted(parents[name])}")

        # level-up learnset
        ls = p["learnset"]
        if not ls:
            yield (f"mon:{name}:learnset:empty", f"{where}: has no level-up moves")
        elif ls[0][0] != 1:
            yield (f"mon:{name}:learnset:start", f"{where}: first level-up move is at level {ls[0][0]}, so a low-level one would know no moves")
        last = 0
        pairs = Counter((lvl, m) for lvl, m in ls)
        for lvl, m in ls:
            if m not in move_names:
                yield (f"mon:{name}:learnset:{m}", f"{where}: learns {m} at level {lvl}, which isn't a valid move")
            if not 1 <= lvl <= 100:
                yield (f"mon:{name}:learnset:{m}:level", f"{where}: learns {m} at level {lvl}, outside 1-100")
            if lvl < last:
                yield (f"mon:{name}:learnset:{m}:order", f"{where}: {m} at level {lvl} comes after a level-{last} move (learnset must go up in level)")
            last = max(last, lvl)
        for (lvl, m), n in pairs.items():
            if n > 1:
                yield (f"mon:{name}:learnset:{m}:{lvl}:dup", f"{where}: learns {m} at level {lvl} {n} times")
        # egg moves
        eggs = Counter(p["egg_moves"])
        for m, n in eggs.items():
            if m not in move_names:
                yield (f"mon:{name}:egg:{m}", f"{where}: egg move {m} isn't a valid move")
            if n > 1:
                yield (f"mon:{name}:egg:{m}:dup", f"{where}: egg move {m} is listed {n} times")
        for t in p["tmhm"]:
            if t not in move_names:
                yield (f"mon:{name}:tmhm:{t}", f"{where}: TM/HM compatibility with {t}, not a valid move")

    # ---------------- Trainers
    for note in data["trainer_count_notes"]:
        yield (f"trainer:{note['class']}:count",
               f"trainer class {note['class']}: {note['in_rom']} parties in the ROM, {note['in_constants']} trainer constants")
    for t in data["trainers"]:
        who = f"{t['id']} \"{t['name']}\""
        if invalid(t["type"]):
            yield (f"trainer:{t['key']}:type", f"{who}: {t['type']}")
            continue
        if not 1 <= len(t["party"]) <= 6:
            yield (f"trainer:{t['key']}:size", f"{who}: party of {len(t['party'])}")
        for slot, pm in enumerate(t["party"], 1):
            mon = pm["species"]
            at = f"{who} slot {slot} {mon} L{pm['level']}"
            if mon not in species:
                yield (f"trainer:{t['key']}:{slot}:species", f"{at}: not a valid species")
                continue
            if not 1 <= pm["level"] <= 100:
                yield (f"trainer:{t['key']}:{slot}:level", f"{at}: level outside 1-100")
            if t["type"] in TRAINER_TYPES_WITH_ITEM and invalid(pm.get("item")):
                yield (f"trainer:{t['key']}:{slot}:item", f"{at}: held item {pm['item']} isn't an item")
            if t["type"] not in TRAINER_TYPES_WITH_MOVES:
                continue
            ms = pm["moves"]
            real = [m for m in ms if m != "NO_MOVE"]
            if not real:
                yield (f"trainer:{t['key']}:{slot}:nomoves", f"{at}: has no moves")
            if "NO_MOVE" in ms and any(m != "NO_MOVE" for m in ms[ms.index("NO_MOVE"):]):
                yield (f"trainer:{t['key']}:{slot}:gap", f"{at}: a move comes after an empty slot {ms}")
            for m, n in Counter(real).items():
                if n > 1:
                    yield (f"trainer:{t['key']}:{slot}:{m}:dup", f"{at}: knows {m} twice")
            legal = learnable_moves(data, mon, pm["level"], parents)
            for m in real:
                if m not in move_names:
                    yield (f"trainer:{t['key']}:{slot}:{m}:invalid", f"{at}: {m} isn't a valid move")
                elif m not in legal:
                    yield (f"trainer-illegal-move:{t['key']}:{mon}:L{pm['level']}:{m}",
                           f"{at}: can't learn {m} by that level (not level-up, TM/HM, tutor or egg move for it or a pre-evolution)")


def load_known():
    known = set()
    if KNOWN_FILE.exists():
        for line in KNOWN_FILE.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                known.add(line)
    return known


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=str(pokedata.REPO_ROOT))
    ap.add_argument("--no-build", action="store_true", help="use the ROM that's already built")
    ap.add_argument("--show-known", action="store_true", help="also list problems already in original Crystal")
    ap.add_argument("--write-known", action="store_true", help="rewrite known_vanilla_issues.txt from this tree (only on unmodified master)")
    a = ap.parse_args()

    data = pokedata.extract(a.repo, build=not a.no_build)
    problems = list(check(data))
    known = load_known()

    if a.write_known:
        header = ("# Problems the data checks find in ORIGINAL Crystal (pret/pokecrystal master).\n"
                  "# They don't fail the checks. Generated with: python3 tests/data/check_data.py --write-known\n"
                  "# Only regenerate this on an unmodified master, or a mod's problems get hidden.\n")
        KNOWN_FILE.write_text(header + "".join(f"{k}  # {msg}\n" for k, msg in problems), encoding="utf-8")
        print(f"Wrote {len(problems)} known issues to {KNOWN_FILE}")
        return 0

    new = [(k, msg) for k, msg in problems if k not in known]
    old = [(k, msg) for k, msg in problems if k in known]
    gone = known - {k for k, _ in problems}

    print(f"Data checks: {len(data['pokemon'])} Pokémon, {len(data['moves'])} moves, "
          f"{len(data['tmhm'])} TM/HM/tutor moves, {len(data['trainers'])} trainer parties")
    if a.show_known and old:
        print(f"\nAlready in original Crystal ({len(old)}, not failures):")
        for _, msg in old:
            print(f"  - {msg}")
    if gone:
        print(f"\nFixed compared with original Crystal ({len(gone)}): {', '.join(sorted(gone))}")
    if new:
        print(f"\nFAIL: {len(new)} problem(s):")
        for _, msg in new:
            print(f"  - {msg}")
        return 1
    print(f"\nPASS: no new problems ({len(old)} known from original Crystal; --show-known lists them)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
