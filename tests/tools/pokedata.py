"""Shared helpers for the pokecrystal test suite.

Reads game data straight out of a built ROM (pokecrystal.gbc + pokecrystal.sym),
and gets every constant's value by asking rgbasm itself, so the checks see
exactly what the game sees, however the .asm source is written.

Standard library only.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROM_NAME = "pokecrystal.gbc"
SYM_NAME = "pokecrystal.sym"
MAP_NAME = "pokecrystal.map"

REPO_ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------
# Toolchain and building


def rgbds_prefix():
    """The RGBDS path prefix (like the Makefile's RGBDS= variable)."""
    prefix = os.environ.get("RGBDS", "")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return prefix


def run_make(repo, target=None, quiet=True):
    """Run make in `repo`. Returns (ok, output)."""
    cmd = ["make", f"-j{os.cpu_count() or 2}"]
    if target:
        cmd.append(target)
    if rgbds_prefix():
        cmd.append(f"RGBDS={rgbds_prefix()}")
    proc = subprocess.run(cmd, cwd=repo, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True)
    if not quiet:
        sys.stdout.write(proc.stdout)
    return proc.returncode == 0, proc.stdout


def ensure_built(repo):
    """Build the ROM (make only rebuilds what changed) or exit with the log."""
    ok, out = run_make(repo)
    if not ok:
        sys.stdout.write(out[-4000:])
        sys.exit("FAIL: the ROM did not build (see make output above)")


# --------------------------------------------------------------------------
# Constants, evaluated by rgbasm

_DEF_RE = re.compile(r"^\s*DEF\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:EQU\b|=|rb\b|rw\b|rl\b)", re.I)
_CONST_RE = re.compile(r"^\s*(const|shift_const|add_tm|add_hm|add_mt|trainerclass)\s+([A-Za-z_][A-Za-z0-9_]*)")


def _scrape_names(path):
    """Constant names defined in one constants file, in source order."""
    names = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split(";", 1)[0]
        m = _CONST_RE.match(line)
        if m:
            kind, name = m.groups()
            if kind == "shift_const":
                names += [name, name + "_F"]
            elif kind == "add_tm":
                names += ["TM_" + name, name + "_TMNUM"]
            elif kind == "add_hm":
                names += ["HM_" + name, name + "_TMNUM"]
            elif kind == "add_mt":
                names += [name + "_TMNUM"]
            else:
                names.append(name)
            continue
        m = _DEF_RE.match(line)
        if m:
            names.append(m.group(1))
    return names


# Register and condition names can't be used as symbols in an expression.
_RGBASM_RESERVED = {"A", "B", "C", "D", "E", "H", "L", "AF", "BC", "DE", "HL", "SP",
                    "NZ", "Z", "NC", "HLI", "HLD"}


class Constants:
    """name -> value for everything in constants/, plus per-file source order."""

    def __init__(self, repo):
        self.repo = Path(repo)
        self.by_file = {}
        for path in sorted((self.repo / "constants").glob("*.asm")):
            self.by_file[path.stem] = _scrape_names(path)
        self.values = self._evaluate()

    def _evaluate(self):
        wanted = []
        seen = set()
        for names in self.by_file.values():
            for n in names:
                if (n not in seen and re.match(r"^[A-Z_][A-Za-z0-9_]*$", n)
                    and n.upper() not in _RGBASM_RESERVED):
                    seen.add(n)
                    wanted.append(n)
        lines = ['INCLUDE "includes.asm"']
        for n in wanted:
            lines.append(f'IF DEF({n})\n\tPRINTLN "{n}=", {n}\nENDC')
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dump_constants.asm"
            src.write_text("\n".join(lines) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [rgbds_prefix() + "rgbasm", "-Q8", "-o", os.devnull, str(src)],
                cwd=self.repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            sys.exit("FAIL: rgbasm could not evaluate the constants:\n" + proc.stderr[-3000:])
        values = {}
        for line in proc.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                v = v.strip()
                try:
                    values[k] = int(v, 0) if not v.startswith("$") else int(v[1:], 16)
                except ValueError:
                    pass
        return values

    def __getitem__(self, name):
        return self.values[name]

    def get(self, name, default=None):
        return self.values.get(name, default)

    def enum(self, file_stem, lo, hi, prefix="", exclude=()):
        """value -> name for names from one file with lo <= value <= hi.
        The first name defined for a value wins (later ones are aliases)."""
        out = {}
        for n in self.by_file[file_stem]:
            if prefix and not n.startswith(prefix):
                continue
            if n in exclude or n not in self.values:
                continue
            v = self.values[n]
            if lo <= v <= hi and v not in out:
                out[v] = n
        return out


# --------------------------------------------------------------------------
# ROM and symbols


class Rom:
    def __init__(self, repo):
        repo = Path(repo)
        self.data = (repo / ROM_NAME).read_bytes()
        self.syms = {}
        for line in (repo / SYM_NAME).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([0-9a-fA-F]+):([0-9a-fA-F]+) (\S+)", line)
            if m:
                bank, addr, name = int(m.group(1), 16), int(m.group(2), 16), m.group(3)
                self.syms[name] = (bank, addr)

    @staticmethod
    def offset(bank, addr):
        if addr < 0x4000:
            return addr
        return bank * 0x4000 + (addr - 0x4000)

    def sym(self, name):
        bank, addr = self.syms[name]
        return bank, addr, self.offset(bank, addr)

    def byte(self, off):
        return self.data[off]

    def word(self, off):
        return self.data[off] | (self.data[off + 1] << 8)


# --------------------------------------------------------------------------
# Charmap (for trainer names)


def load_charmap(repo):
    decode = {}
    text = (Path(repo) / "constants" / "charmap.asm").read_text(encoding="utf-8")
    for m in re.finditer(r'^\s*charmap\s+"((?:[^"\\]|\\.)*)"\s*,\s*\$([0-9a-fA-F]+)', text, re.M):
        s, b = m.group(1), int(m.group(2), 16)
        plain = all(32 <= ord(c) < 127 for c in s)
        if b not in decode or (plain and not decode[b][1]):
            decode[b] = (s, plain)
    return {b: s for b, (s, _) in decode.items()}


# --------------------------------------------------------------------------
# Data extraction


def extract(repo, build=True):
    """Everything the checks and the change report need, as plain Python data
    keyed by constant names. Raises/sys.exits on a ROM it can't read."""
    repo = Path(repo)
    if build:
        ensure_built(repo)
    c = Constants(repo)
    rom = Rom(repo)
    charmap = load_charmap(repo)

    num_mons = c["NUM_POKEMON"]
    num_moves = c["NUM_ATTACKS"]
    species = c.enum("pokemon_constants", 1, num_mons)
    moves = c.enum("move_constants", 1, num_moves)
    # Only real item ids: names defined with const/add_tm/add_hm, not helper DEFs
    # such as TM01 or SAFARI_BALL that share a value with a real item.
    item_names = set()
    for line in (repo / "constants" / "item_constants.asm").read_text().splitlines():
        m = _CONST_RE.match(line.split(";", 1)[0])
        if m and m.group(1) in ("const", "add_tm", "add_hm"):
            item_names.add(("TM_" if m.group(1) == "add_tm" else
                            "HM_" if m.group(1) == "add_hm" else "") + m.group(2))
    items = c.enum("item_constants", 1, 0xFF,
                   exclude=set(c.by_file["item_constants"]) - item_names)

    type_names = {}
    for n in c.by_file["type_constants"]:
        if n in c.values and n not in ("PHYSICAL", "SPECIAL", "UNUSED_TYPES", "UNUSED_TYPES_END",
                                       "TYPES_END", "NUM_TYPES", "POKEDEX_TYPE_STRING_LENGTH"):
            type_names.setdefault(c[n], n)
    # BIRD and CURSE_TYPE get names too; the checks decide where they're allowed.
    real_types = type_names
    effects = c.enum("move_effect_constants", 0, c["NUM_MOVE_EFFECTS"] - 1, prefix="EFFECT_")
    growth = c.enum("pokemon_data_constants", 0, c["NUM_GROWTH_RATES"] - 1, prefix="GROWTH_")
    egg_groups = c.enum("pokemon_data_constants", 1, 15, prefix="EGG_")
    evolve = c.enum("pokemon_data_constants", 1, 5, prefix="EVOLVE_")
    happiness_tr = c.enum("pokemon_data_constants", 1, 3, prefix="TR_")
    stat_tr = c.enum("pokemon_data_constants", 1, 3, prefix="ATK_")
    gender_names = {c[n]: n for n in c.by_file["pokemon_data_constants"]
                    if n.startswith("GENDER_") and n in c.values}
    gender_names = {(v & 0xFF): n for v, n in gender_names.items()}

    def mon(v):
        return species.get(v, f"INVALID_SPECIES_{v}")

    def mv(v):
        return moves.get(v, f"INVALID_MOVE_{v}")

    def item(v):
        if v == 0:
            return "NO_ITEM"
        return items.get(v, f"INVALID_ITEM_{v}")

    def typ(v):
        return real_types.get(v, f"INVALID_TYPE_{v}")

    # --- TM/HM/tutor table
    num_tmhm = c["NUM_TM_HM_TUTOR"]
    _, _, off = rom.sym("TMHMMoves")
    tmhm_moves = [rom.byte(off + i) for i in range(num_tmhm)]
    tmhm_terminator = rom.byte(off + num_tmhm)
    tmhm = []
    for i, m in enumerate(tmhm_moves, 1):
        if i <= c["NUM_TMS"]:
            label = f"TM{i:02d}"
        elif i <= c["NUM_TMS"] + c["NUM_HMS"]:
            label = f"HM{i - c['NUM_TMS']:02d}"
        else:
            label = f"MT{i - c['NUM_TMS'] - c['NUM_HMS']:02d}"
        tmhm.append({"slot": label, "move": mv(m), "move_id": m})

    # --- Moves
    _, _, moff = rom.sym("Moves")
    mlen = c["MOVE_LENGTH"]
    move_data = {}
    for mid in range(1, num_moves + 1):
        base = moff + (mid - 1) * mlen
        b = rom.data[base:base + mlen]
        move_data[mv(mid)] = {
            "id": mid,
            "anim": b[c["MOVE_ANIM"]],
            "effect": effects.get(b[c["MOVE_EFFECT"]], f"INVALID_EFFECT_{b[c['MOVE_EFFECT']]}"),
            "power": b[c["MOVE_POWER"]],
            "type": typ(b[c["MOVE_TYPE"]]),
            "accuracy": round(b[c["MOVE_ACC"]] * 100 / 255),
            "accuracy_raw": b[c["MOVE_ACC"]],
            "pp": b[c["MOVE_PP"]],
            "effect_chance": round(b[c["MOVE_CHANCE"]] * 100 / 255),
            "effect_chance_raw": b[c["MOVE_CHANCE"]],
        }

    # --- Base data
    _, _, boff = rom.sym("BaseData")
    size = c["BASE_DATA_SIZE"]
    tm_bytes = (num_tmhm + 7) // 8
    stat_names = ["hp", "atk", "def", "spd", "sat", "sdf"]
    mons = {}
    for sid in range(1, num_mons + 1):
        b = rom.data[boff + (sid - 1) * size: boff + sid * size]
        bits = b[c["BASE_TMHM"]: c["BASE_TMHM"] + tm_bytes]
        learn, extra_bits = [], []
        for i in range(tm_bytes * 8):
            if bits[i // 8] & (1 << (i % 8)):
                if i < num_tmhm:
                    learn.append(tmhm[i]["move"])
                else:
                    extra_bits.append(i + 1)
        eg = b[c["BASE_EGG_GROUPS"]]
        mons[mon(sid)] = {
            "id": sid,
            "dex_no": b[c["BASE_DEX_NO"]],
            "stats": dict(zip(stat_names, b[c["BASE_STATS"]: c["BASE_STATS"] + 6])),
            "types": [typ(b[c["BASE_TYPE_1"]]), typ(b[c["BASE_TYPE_2"]])],
            "catch_rate": b[c["BASE_CATCH_RATE"]],
            "base_exp": b[c["BASE_EXP"]],
            "items": [item(b[c["BASE_ITEM_1"]]), item(b[c["BASE_ITEM_2"]])],
            "gender": gender_names.get(b[c["BASE_GENDER"]], f"RATIO_{b[c['BASE_GENDER']]}"),
            "egg_steps": b[c["BASE_EGG_STEPS"]],
            "growth": growth.get(b[c["BASE_GROWTH_RATE"]], f"INVALID_GROWTH_{b[c['BASE_GROWTH_RATE']]}"),
            "egg_groups": [egg_groups.get(eg >> 4, f"INVALID_EGG_GROUP_{eg >> 4}"),
                           egg_groups.get(eg & 15, f"INVALID_EGG_GROUP_{eg & 15}")],
            "tmhm": learn,
            "tmhm_extra_bits": extra_bits,
        }

    # --- Evolutions and level-up learnsets
    ebank, _, eoff = rom.sym("EvosAttacksPointers")
    for sid in range(1, num_mons + 1):
        ptr = rom.word(eoff + (sid - 1) * 2)
        p = rom.offset(ebank, ptr)
        evos, learnset = [], []
        while rom.byte(p) != 0:
            method = rom.byte(p)
            name = evolve.get(method, f"INVALID_METHOD_{method}")
            if method == c["EVOLVE_STAT"]:
                lvl, cond, target = rom.data[p + 1:p + 4]
                evos.append({"method": name, "level": lvl,
                             "condition": stat_tr.get(cond, f"INVALID_STAT_CONDITION_{cond}"),
                             "into": mon(target)})
                p += 4
            else:
                param, target = rom.data[p + 1:p + 3]
                e = {"method": name, "into": mon(target)}
                if method == c["EVOLVE_LEVEL"]:
                    e["level"] = param
                elif method == c["EVOLVE_ITEM"]:
                    e["item"] = item(param)
                elif method == c["EVOLVE_TRADE"]:
                    e["item"] = "NONE" if param == 0xFF else item(param)
                elif method == c["EVOLVE_HAPPINESS"]:
                    e["time"] = happiness_tr.get(param, f"INVALID_TIME_{param}")
                else:
                    e["param"] = param
                evos.append(e)
                p += 3
                if name.startswith("INVALID"):
                    break
        p += 1
        while rom.byte(p) != 0:
            learnset.append([rom.byte(p), mv(rom.byte(p + 1))])
            p += 2
            if len(learnset) > 100:
                break
        mons[mon(sid)]["evolutions"] = evos
        mons[mon(sid)]["learnset"] = learnset

    # --- Egg moves
    gbank, _, goff = rom.sym("EggMovePointers")
    for sid in range(1, num_mons + 1):
        p = rom.offset(gbank, rom.word(goff + (sid - 1) * 2))
        eggs = []
        while rom.byte(p) != 0xFF and len(eggs) < 64:
            eggs.append(mv(rom.byte(p)))
            p += 1
        mons[mon(sid)]["egg_moves"] = eggs

    # --- Trainers
    trainer_types = c.enum("trainer_data_constants", 0, c["NUM_TRAINERTYPES"] - 1, prefix="TRAINERTYPE_")
    classes = {}
    cls_order = []
    current = None
    for line in (repo / "constants" / "trainer_constants.asm").read_text().splitlines():
        m = _CONST_RE.match(line.split(";", 1)[0])
        if not m:
            continue
        if m.group(1) == "trainerclass":
            current = m.group(2)
            classes[current] = []
            cls_order.append(current)
        elif m.group(1) == "const" and current:
            classes[current].append(m.group(2))
    num_classes = c["NUM_TRAINER_CLASSES"]
    tbank, _, toff = rom.sym("TrainerGroups")
    group_ptrs = [rom.offset(tbank, rom.word(toff + i * 2)) for i in range(num_classes)]
    trainers = []
    trainer_notes = []
    for ci in range(num_classes):
        cls = cls_order[ci + 1]  # skip TRAINER_NONE
        start = group_ptrs[ci]
        later = sorted(x for x in group_ptrs if x > start)
        end = later[0] if later else None
        expected = len(classes[cls])
        p = start
        idx = 0
        while (end is not None and p < end) or (end is None and idx < expected):
            idx += 1
            name = ""
            q = p
            while rom.byte(q) != 0x50 and q - p < 32:
                name += charmap.get(rom.byte(q), f"<{rom.byte(q):02x}>")
                q += 1
            q += 1
            ttype = rom.byte(q)
            q += 1
            tname = trainer_types.get(ttype, f"INVALID_TRAINERTYPE_{ttype}")
            party = []
            while rom.byte(q) != 0xFF and len(party) < 7:
                pm = {"level": rom.byte(q), "species": mon(rom.byte(q + 1))}
                q += 2
                if tname in ("TRAINERTYPE_ITEM", "TRAINERTYPE_ITEM_MOVES"):
                    pm["item"] = item(rom.byte(q))
                    q += 1
                if tname in ("TRAINERTYPE_MOVES", "TRAINERTYPE_ITEM_MOVES"):
                    pm["moves"] = [("NO_MOVE" if x == 0 else mv(x)) for x in rom.data[q:q + 4]]
                    q += 4
                party.append(pm)
                if tname.startswith("INVALID"):
                    break
            q += 1
            const = classes[cls][idx - 1] if idx <= expected else None
            trainers.append({
                "class": cls, "index": idx, "const": const, "name": name,
                "type": tname, "party": party,
                "id": f"{cls} #{idx}" + (f" ({const})" if const else ""),
                "key": f"{cls}.{idx}",
            })
            p = q
            if tname.startswith("INVALID") or idx > 200:
                break
        if idx != expected:
            trainer_notes.append({"class": cls, "in_rom": idx, "in_constants": expected})

    return {
        "constants": {
            "NUM_POKEMON": num_mons, "NUM_ATTACKS": num_moves,
            "NUM_TMS": c["NUM_TMS"], "NUM_HMS": c["NUM_HMS"], "NUM_TUTORS": c["NUM_TUTORS"],
        },
        "species": [species[i] for i in sorted(species)],
        "move_list": [moves[i] for i in sorted(moves)],
        "item_ids": {n: v for v, n in items.items()},
        "types": sorted(n for n in real_types.values() if n not in ("BIRD", "CURSE_TYPE")),
        "tmhm": tmhm,
        "tmhm_terminator": tmhm_terminator,
        "moves": move_data,
        "pokemon": mons,
        "trainers": trainers,
        "trainer_count_notes": trainer_notes,
    }


# --------------------------------------------------------------------------
# A clean copy of another git ref (e.g. original Crystal on master), built


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, stdout=subprocess.PIPE,
                          text=True).stdout.strip()


def cache_dir():
    root = os.environ.get("POKECRYSTAL_TESTS_CACHE") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "pokecrystal-tests")
    Path(root).mkdir(parents=True, exist_ok=True)
    return Path(root)


def default_base_ref(repo):
    """origin/master if it exists, else master."""
    for ref in ("origin/master", "master"):
        try:
            git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
            return ref
        except subprocess.CalledProcessError:
            pass
    sys.exit("FAIL: no base ref found (fetch master, or pass --base)")


def base_ref_commit(repo, ref):
    """The commit to compare against: where this branch left `ref`."""
    try:
        return git(repo, "merge-base", "HEAD", ref)
    except subprocess.CalledProcessError:
        return git(repo, "rev-parse", ref + "^{commit}")


def build_ref(repo, commit):
    """Export `commit` into the cache and build it there. Returns its path."""
    dest = cache_dir() / f"tree-{commit[:12]}"
    if not (dest / ROM_NAME).exists():
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        archive = subprocess.run(["git", "archive", "--format=tar", commit], cwd=repo,
                                 check=True, stdout=subprocess.PIPE).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
        ok, out = run_make(dest)
        if not ok:
            sys.stdout.write(out[-4000:])
            sys.exit(f"FAIL: the base commit {commit[:12]} did not build")
    return dest


def extract_ref(repo, commit):
    """Game data for another commit, cached as JSON."""
    import hashlib
    here = Path(__file__).resolve().parent
    tool_hash = hashlib.sha1(b"".join(f.read_bytes() for f in sorted(here.glob("*.py")))).hexdigest()[:8]
    cached = cache_dir() / f"data-{commit[:12]}-{tool_hash}.json"
    if cached.exists():
        return json.loads(cached.read_text(encoding="utf-8"))
    tree = build_ref(repo, commit)
    data = extract(tree, build=False)
    dump_json(data, cached)
    return data


def dump_json(data, path):
    Path(path).write_text(json.dumps(data, indent=1, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Dump the game data from a built ROM as JSON.")
    ap.add_argument("--repo", default=str(REPO_ROOT))
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("-o", "--output", default="-")
    a = ap.parse_args()
    d = extract(a.repo, build=not a.no_build)
    if a.output == "-":
        json.dump(d, sys.stdout, indent=1)
    else:
        dump_json(d, a.output)
