"""Tiny parser for the `const_def` / `const` blocks in constants/*.asm.

The ROM under test is expected to be built from the same checkout as these
tests, so IDs read here match the ROM. Names are the asm names, e.g.
"THUNDERBOLT", "PSYCHIC_M", "PIKACHU", "FIRE".
"""
import os
import re

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def _parse(path):
    out = {}
    value, step = 0, 1
    for raw in open(path, encoding="utf-8"):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"const_def\s*(.*)$", line)
        if m:
            args = [a.strip() for a in m.group(1).split(",") if a.strip()]
            value = _num(args[0]) if args else 0
            step = _num(args[1]) if len(args) > 1 else 1
            continue
        m = re.match(r"const_skip\s*(.*)$", line)
        if m:
            value += step * (_num(m.group(1)) if m.group(1).strip() else 1)
            continue
        m = re.match(r"const_next\s+(.*)$", line)
        if m:
            value = _num(m.group(1))
            continue
        m = re.match(r"const\s+(\w+)", line)
        if m:
            out[m.group(1)] = value
            value += step
    return out


def _num(s):
    s = s.strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    if s.startswith("%"):
        return int(s[1:], 2)
    return int(s)


class Constants:
    def __init__(self, repo=REPO):
        c = os.path.join(repo, "constants")
        self.species = _parse(os.path.join(c, "pokemon_constants.asm"))
        self.moves = _parse(os.path.join(c, "move_constants.asm"))
        self.types = _parse(os.path.join(c, "type_constants.asm"))
        self.items = _parse(os.path.join(c, "item_constants.asm"))
        self.effects = _parse(os.path.join(c, "move_effect_constants.asm"))
        self.move_names = {v: k for k, v in self.moves.items()}
        self.species_names = {v: k for k, v in self.species.items()}
        self.type_names = {v: k for k, v in self.types.items()}
        self.effect_names = {v: k for k, v in self.effects.items()}

    def move(self, name_or_id):
        return name_or_id if isinstance(name_or_id, int) else self.moves[name_or_id]

    def mon(self, name_or_id):
        return name_or_id if isinstance(name_or_id, int) else self.species[name_or_id]

    def item(self, name_or_id):
        if name_or_id is None:
            return 0
        return name_or_id if isinstance(name_or_id, int) else self.items[name_or_id]
