#!/usr/bin/env python3
"""Change report: what this branch changes compared with original Crystal.

Builds this tree and the base commit (by default where this branch left
origin/master, which is unmodified pret/pokecrystal), reads the game data out
of both ROMs, and writes a Markdown report of every difference in:

  - Pokémon: base stats, types, catch rate, items, growth, egg groups,
    evolutions, level-up learnsets, TM/HM/tutor compatibility, egg moves
  - Moves: power, type, accuracy, PP, effect, effect chance
  - TM/HM/tutor assignments
  - Trainer teams
  - Every trainer fight that uses a changed move (including moves trainers get
    automatically from level-up learnsets), and fights whose auto-filled moves
    changed because a learnset changed
  - Source files changed outside the data tables (engine code etc.), which the
    data comparison can't see and need a purpose-written test

Usage:
    python3 tests/report/change_report.py                 # print the report
    python3 tests/report/change_report.py -o report.md    # also save it
    python3 tests/report/change_report.py --base <git ref>
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import pokedata  # noqa: E402
from legality import default_moves  # noqa: E402

MOVE_FIELDS = [("power", "Power"), ("type", "Type"), ("accuracy", "Accuracy %"), ("pp", "PP"),
               ("effect", "Effect"), ("effect_chance", "Effect chance %")]
STAT_ORDER = ["hp", "atk", "def", "spd", "sat", "sdf"]
STAT_LABEL = {"hp": "HP", "atk": "Atk", "def": "Def", "spd": "Spe", "sat": "SpA", "sdf": "SpD"}

# Data tables the comparison covers; other changed files get listed for a human/test.
DATA_PATHS = ("data/pokemon/base_stats/", "data/pokemon/evos_attacks.asm",
              "data/pokemon/egg_moves.asm", "data/moves/moves.asm", "data/trainers/parties.asm",
              "data/moves/tmhm_moves.asm")
IGNORED_PATHS = ("tests/", ".", "docs/", "README", "balance-mod-changes.md", "INSTALL.md", "FAQ.md")


def nice(name):
    return name.replace("_", " ").title() if name else name


def fmt_moves(ms):
    return ", ".join(nice(m) for m in ms if m != "NO_MOVE") or "(none)"


def trainer_name(t):
    return "(rival)" if t["name"] == "?" else t["name"]


def actual_moves(data, pm):
    """The moves a trainer's Pokémon really has in battle."""
    if "moves" in pm:
        return [m for m in pm["moves"] if m != "NO_MOVE"]
    mon = data["pokemon"].get(pm["species"])
    return default_moves(mon["learnset"], pm["level"]) if mon else []


def diff_list(old, new):
    o, n = list(old), list(new)
    added = [x for x in n if x not in o]
    removed = [x for x in o if x not in n]
    return added, removed


def pokemon_section(old, new):
    out = []
    for name in new["species"]:
        a, b = old["pokemon"].get(name), new["pokemon"][name]
        if a is None:
            out.append(f"### {nice(name)}\n- New species\n")
            continue
        lines = []
        if a["stats"] != b["stats"]:
            parts = []
            for s in STAT_ORDER:
                if a["stats"][s] != b["stats"][s]:
                    parts.append(f"{STAT_LABEL[s]} {a['stats'][s]} → **{b['stats'][s]}**")
                else:
                    parts.append(f"{STAT_LABEL[s]} {b['stats'][s]}")
            bst_a, bst_b = sum(a["stats"].values()), sum(b["stats"].values())
            lines.append(f"- Base stats: {', '.join(parts)} (total {bst_a} → {bst_b})")
        for key, label in [("types", "Types"), ("catch_rate", "Catch rate"), ("base_exp", "Base EXP"),
                           ("items", "Wild held items"), ("gender", "Gender ratio"),
                           ("egg_steps", "Egg cycles"), ("growth", "Growth rate"), ("egg_groups", "Egg groups")]:
            if a[key] != b[key]:
                fa = " / ".join(nice(x) for x in a[key]) if isinstance(a[key], list) else nice(str(a[key]))
                fb = " / ".join(nice(x) for x in b[key]) if isinstance(b[key], list) else nice(str(b[key]))
                lines.append(f"- {label}: {fa} → **{fb}**")
        if a["evolutions"] != b["evolutions"]:
            def evo_str(e):
                cond = {k: v for k, v in e.items() if k not in ("method", "into")}
                return f"{nice(e['into'])} ({nice(e['method'].replace('EVOLVE_', ''))} {' '.join(nice(str(v)) for v in cond.values())})".replace(" )", ")")
            lines.append(f"- Evolutions: {'; '.join(map(evo_str, a['evolutions'])) or 'none'} → "
                         f"**{'; '.join(map(evo_str, b['evolutions'])) or 'none'}**")
        if a["learnset"] != b["learnset"]:
            la = [tuple(x) for x in a["learnset"]]
            lb = [tuple(x) for x in b["learnset"]]
            added, removed = diff_list(la, lb)
            if added:
                lines.append("- Level-up moves added: " + ", ".join(f"{nice(m)} (L{l})" for l, m in added))
            if removed:
                lines.append("- Level-up moves removed: " + ", ".join(f"{nice(m)} (L{l})" for l, m in removed))
            if not added and not removed:
                lines.append("- Level-up moves reordered")
        added, removed = diff_list(a["tmhm"], b["tmhm"])
        tm_slot = {t["move"]: t["slot"] for t in new["tmhm"]}
        tm_slot_old = {t["move"]: t["slot"] for t in old["tmhm"]}
        if added:
            lines.append("- TM/HM/tutor added: " + ", ".join(f"{tm_slot.get(m, '?')} {nice(m)}" for m in added))
        if removed:
            lines.append("- TM/HM/tutor removed: " + ", ".join(f"{tm_slot_old.get(m, '?')} {nice(m)}" for m in removed))
        added, removed = diff_list(a["egg_moves"], b["egg_moves"])
        if added:
            lines.append("- Egg moves added: " + ", ".join(nice(m) for m in added))
        if removed:
            lines.append("- Egg moves removed: " + ", ".join(nice(m) for m in removed))
        if lines:
            out.append(f"### {nice(name)}\n" + "\n".join(lines) + "\n")
    return out


def moves_section(old, new):
    rows = []
    changed = set()
    for name in new["move_list"]:
        a, b = old["moves"].get(name), new["moves"][name]
        if a is None:
            rows.append(f"| {nice(name)} | new move | |")
            changed.add(name)
            continue
        diffs = []
        for key, label in MOVE_FIELDS:
            if a[key] != b[key]:
                va, vb = a[key], b[key]
                if key in ("type", "effect"):
                    va, vb = nice(va.replace("EFFECT_", "")), nice(vb.replace("EFFECT_", ""))
                diffs.append(f"{label} {va} → **{vb}**")
        if diffs:
            changed.add(name)
            rows.append(f"| {nice(name)} | {'; '.join(diffs)} |")
    return rows, changed


def tmhm_section(old, new):
    rows = []
    o = {t["slot"]: t["move"] for t in old["tmhm"]}
    for t in new["tmhm"]:
        if o.get(t["slot"]) != t["move"]:
            rows.append(f"- {t['slot']}: {nice(o.get(t['slot'], 'none'))} → **{nice(t['move'])}**")
    return rows


def trainers_section(old, new):
    out = []
    o = {t["key"]: t for t in old["trainers"]}
    for t in new["trainers"]:
        a = o.get(t["key"])
        if a is None:
            out.append(f"- **{t['id']}** \"{trainer_name(t)}\": new trainer")
            continue
        if a["party"] == t["party"] and a["type"] == t["type"] and a["name"] == t["name"]:
            continue
        lines = []
        for i in range(max(len(a["party"]), len(t["party"]))):
            pa = a["party"][i] if i < len(a["party"]) else None
            pb = t["party"][i] if i < len(t["party"]) else None
            if pa == pb:
                continue

            def desc(pm):
                if pm is None:
                    return "(empty)"
                s = f"L{pm['level']} {nice(pm['species'])}"
                if pm.get("item") and pm["item"] != "NO_ITEM":
                    s += f" @ {nice(pm['item'])}"
                if "moves" in pm:
                    s += f" [{fmt_moves(pm['moves'])}]"
                return s
            lines.append(f"  - Slot {i + 1}: {desc(pa)} → **{desc(pb)}**")
        out.append(f"- **{t['id']}** \"{trainer_name(t)}\"\n" + "\n".join(lines))
    gone = set(o) - {t["key"] for t in new["trainers"]}
    for k in sorted(gone):
        out.append(f"- **{o[k]['id']}** \"{o[k]['name']}\": removed")
    return out


def code_effects(changed_files, new):
    """Move effects whose engine file changed, e.g.
    engine/battle/move_effects/fury_cutter.asm -> EFFECT_FURY_CUTTER."""
    effects = set(m["effect"] for m in new["moves"].values())
    hits = {}
    for f in changed_files:
        if f.startswith("engine/battle/move_effects/") and f.endswith(".asm"):
            eff = "EFFECT_" + Path(f).stem.upper()
            if eff in effects:
                hits[eff] = f
    return hits


def affected_fights(old, new, changed_moves):
    """Trainer fights that use a changed move, or whose auto-filled moveset changed."""
    o = {t["key"]: t for t in old["trainers"]}
    uses, refilled = [], []
    for t in new["trainers"]:
        hits = []
        for pm in t["party"]:
            ms = actual_moves(new, pm)
            hit = [m for m in ms if m in changed_moves]
            if hit:
                hits.append(f"L{pm['level']} {nice(pm['species'])}: " + ", ".join(nice(m) for m in hit))
        if hits:
            uses.append((t, hits))
        a = o.get(t["key"])
        if a and a["party"] == t["party"]:
            diffs = []
            for pa, pb in zip(a["party"], t["party"]):
                if "moves" in pb:
                    continue
                ma, mb = actual_moves(old, pa), actual_moves(new, pb)
                if ma != mb:
                    diffs.append(f"L{pb['level']} {nice(pb['species'])}: {fmt_moves(ma)} → **{fmt_moves(mb)}**")
            if diffs:
                refilled.append((t, diffs))
    return uses, refilled


def changed_source_files(repo, base_commit):
    try:
        out = pokedata.git(repo, "diff", "--name-only", base_commit)
        untracked = pokedata.git(repo, "ls-files", "--others", "--exclude-standard")
    except subprocess.CalledProcessError:
        return []
    files = sorted(set(filter(None, out.splitlines() + untracked.splitlines())))
    return files


def build_report(repo, base_ref, build=True):
    base_commit = pokedata.base_ref_commit(repo, base_ref)
    new = pokedata.extract(repo, build=build)
    old = pokedata.extract_ref(repo, base_commit)

    files = changed_source_files(repo, base_commit)
    other_files = [f for f in files if not f.startswith(DATA_PATHS) and not f.startswith(IGNORED_PATHS)
                   and not f.endswith((".md",))]

    mons = pokemon_section(old, new)
    move_rows, changed_moves = moves_section(old, new)
    code_hits = code_effects(files, new)
    code_moves = {n for n, m in new["moves"].items() if m["effect"] in code_hits}
    all_changed = changed_moves | code_moves
    tm_rows = tmhm_section(old, new)
    trainer_rows = trainers_section(old, new)
    uses, refilled = affected_fights(old, new, all_changed)

    L = []
    L.append("# Change report")
    L.append("")
    head = pokedata.git(repo, "rev-parse", "--short", "HEAD")
    L.append(f"Compared this tree (HEAD `{head}`{' + uncommitted changes' if pokedata.git(repo, 'status', '--porcelain', '--untracked-files=no') else ''}) "
             f"with original Crystal at `{base_commit[:10]}` ({base_ref}).")
    L.append("")
    L.append("| Area | Changes |")
    L.append("|---|---|")
    L.append(f"| Pokémon | {len(mons)} |")
    L.append(f"| Moves (data) | {len(move_rows)} |")
    L.append(f"| Moves (engine code) | {len(code_moves)} |")
    L.append(f"| TM/HM/tutor slots | {len(tm_rows)} |")
    L.append(f"| Trainer teams | {len(trainer_rows)} |")
    L.append(f"| Trainer fights using a changed move | {len(uses)} |")
    L.append(f"| Trainer fights with different auto-filled moves | {len(refilled)} |")
    L.append(f"| Other source files changed | {len(other_files)} |")
    L.append("")

    if mons:
        L.append("## Pokémon")
        L.append("")
        L.extend(mons)
    if move_rows:
        L.append("## Moves")
        L.append("")
        L.append("| Move | Change |")
        L.append("|---|---|")
        L.extend(move_rows)
        L.append("")
    if code_hits:
        L.append("## Move effects changed in engine code")
        L.append("")
        for eff, f in sorted(code_hits.items()):
            ms = sorted(n for n, m in new["moves"].items() if m["effect"] == eff)
            L.append(f"- `{f}` → {nice(eff.replace('EFFECT_', ''))}: used by {', '.join(nice(m) for m in ms)}. "
                     "Needs a purpose-written emulator test.")
        L.append("")
    if tm_rows:
        L.append("## TM/HM/tutor moves")
        L.append("")
        L.extend(tm_rows)
        L.append("")
    if trainer_rows:
        L.append("## Trainer teams")
        L.append("")
        L.extend(trainer_rows)
        L.append("")
    if uses:
        L.append("## Trainer fights that use a changed move")
        L.append("")
        L.append("Includes moves trainers get automatically from level-up learnsets. "
                 f"{len(uses)} fights.")
        L.append("")
        L.append("<details><summary>Show all</summary>")
        L.append("")
        L.append("| Trainer | Name | Pokémon: changed moves |")
        L.append("|---|---|---|")
        for t, hits in uses:
            L.append(f"| {t['id']} | {trainer_name(t)} | {'<br>'.join(hits)} |")
        L.append("")
        L.append("</details>")
        L.append("")
    if refilled:
        L.append("## Trainer fights whose auto-filled moves changed")
        L.append("")
        L.append("These trainers have no set movesets; they get their last four level-up moves, "
                 "so a learnset change gives them different moves.")
        L.append("")
        L.append("<details><summary>Show all</summary>")
        L.append("")
        for t, diffs in refilled:
            L.append(f"- **{t['id']}** \"{trainer_name(t)}\": " + "; ".join(diffs))
        L.append("")
        L.append("</details>")
        L.append("")
    if other_files:
        L.append("## Other source files changed")
        L.append("")
        L.append("The data comparison can't see what these do. Code and mechanics changes need a purpose-written test (see tests/README.md).")
        L.append("")
        for f in other_files:
            L.append(f"- `{f}`")
        L.append("")
    if not any([mons, move_rows, code_hits, tm_rows, trainer_rows, other_files]):
        L.append("No gameplay data changes found.")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=str(pokedata.REPO_ROOT))
    ap.add_argument("--base", help="git ref of original Crystal to compare with (default origin/master)")
    ap.add_argument("--no-build", action="store_true", help="use this tree's ROM as already built")
    ap.add_argument("-o", "--output", help="also write the report to this file")
    a = ap.parse_args()
    base = a.base or pokedata.default_base_ref(a.repo)
    report = build_report(a.repo, base, build=not a.no_build)
    sys.stdout.write(report)
    if a.output:
        Path(a.output).write_text(report, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and not a.output:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
