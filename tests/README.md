# Tests

Checks for this Pokémon Crystal mod. Everything here is standard-library Python 3
plus the normal build tools (rgbds 1.0.4, make, gcc).

## Running

```sh
python3 tests/run_all.py
```

If rgbds isn't on your PATH, point at it the same way as for make:
`RGBDS=/path/to/rgbds/ python3 tests/run_all.py`.

That runs three things, and exits non-zero if any fails:

| Suite | Command | What it checks |
|---|---|---|
| Build check | `python3 tests/build/check_build.py` | The ROM builds with plain `make`; no ROM bank that a change made smaller drops below 64 free bytes (warning under 256); a BPS patch made from the ROM applies to a clean Crystal ROM and gives back the same file. Saves the patch as `pokecrystal.bps`. |
| Data checks | `python3 tests/data/check_data.py` | Every Pokémon's types, base stats, evolutions, learnsets, egg moves and TM/HM flags are valid; no duplicate or out-of-range move IDs; TM/HM/tutor table is valid; every trainer's Pokémon, items and moves are valid and every set move is one that Pokémon can actually learn by that level. Lists every failure. |
| Change report | `python3 tests/report/change_report.py` | Not pass/fail. Compares this tree with original Crystal (`origin/master`) and lists every change to Pokémon, moves, TM/HMs and trainer teams, every trainer fight that uses a changed move, and code files changed outside the data tables. |

The checks read the data out of the **built ROM** (using `pokecrystal.sym`) and get
constant values from rgbasm itself, so they test what the game actually contains.
The original Crystal ROM is built from `origin/master` into `~/.cache/pokecrystal-tests/`
(set `POKECRYSTAL_TESTS_CACHE` to move it). Pass `--base <ref>` to compare with something else.

On GitHub, `.github/workflows/tests.yml` runs the suite on every pull request, puts
the change report on the run's summary page, and attaches the report and patch.

## Problems already in original Crystal

The original game breaks some of these rules (Morty's Haunter knows Mimic, Muk's
learnset is out of order, and so on). Those are listed in
`tests/data/known_vanilla_issues.txt` and don't fail the checks; the run says how
many there are and `--show-known` lists them. If a mod fixes one, the run says so.
Only regenerate the file (`--write-known`) on an unmodified master.

## When a change needs a new test

Project rule: every change to a move, Pokémon, trainer, or game mechanic adds or
updates a test in the same PR, and the full suite passes before the PR is opened.

- **Data-only changes** (base stats, types, learnsets, TM/HM compatibility, move
  power/accuracy/PP/type, trainer teams): already covered. The data checks validate
  them and the change report lists them. No hand-written test needed; note in the PR
  that the change report ran.
- **New mechanics, move effects, or other engine code** (anything under `engine/`,
  `home/`, or a new effect in `data/moves/effects.asm`): needs a purpose-written
  emulator test. The change report flags these under "Other source files changed"
  and, for `engine/battle/move_effects/<name>.asm`, names the moves affected.

## Adding a test

- **A new data rule:** add it to `check()` in `tests/data/check_data.py`. Each problem
  is a `(key, message)` pair; the key must be stable (no counts or addresses) so it
  can be listed in the known-issues file. Use the parsed data from
  `tests/tools/pokedata.py` (`extract()` returns plain dicts keyed by constant name;
  run `python3 tests/tools/pokedata.py -o data.json` to see the shape).
- **A new suite** (such as emulator tests): put it in its own folder under `tests/`
  with an entry script named `run_suite.py` that exits 0 on pass. `run_all.py` picks
  up every `tests/*/run_suite.py` automatically.

## Layout

```
tests/
  run_all.py                    runs everything
  build/check_build.py          build, bank space, patch
  data/check_data.py            data checks
  data/known_vanilla_issues.txt problems already in original Crystal
  report/change_report.py       change report
  tools/pokedata.py             reads constants and game data from the built ROM
  tools/legality.py             which moves a Pokémon can know at a level
  tools/bps.py                  BPS patch writer/applier
```
