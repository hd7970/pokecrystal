# Emulator mechanics tests

These tests play real battles in the built ROM, headless in [PyBoy](https://github.com/Baekalfen/PyBoy), and check what the battle engine actually does: damage, status, stat stages, accuracy, critical hits and type matchups. Use them for any change the data checks can't see, such as a new move effect or an edit to the engine.

## Running

```sh
pip install -r tests/mechanics/requirements.txt
make                                            # builds pokecrystal.gbc and pokecrystal.sym
python3 tests/mechanics/run_suite.py            # about a minute
python3 tests/mechanics/run_suite.py --rom other.gbc --baseline-rom clean.gbc
python3 tests/mechanics/run_suite.py -k "status or crit" -x   # extra args go to pytest
```

The ROM's `.sym` file must sit next to it, because the harness finds code and RAM addresses by name. `tests/run_all.py` picks this suite up automatically through `run_suite.py`.

The first run boots the ROM, mashes A through the intro to the bedroom, and caches that save state in `tests/mechanics/.cache/`, keyed by the ROM's SHA-1. Each battle starts from that state, so a battle takes about half a second.

## How a battle is set up

```python
from harness.battle import Mon, BRN
from harness.expect import expected_damage

def test_example(battle):                      # `battle` fixture: fresh Battle, seed 12345
    battle.player = Mon("MACHAMP", 50, ["CROSS_CHOP", "LEER"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"], status=BRN)
    battle.rng.no_luck()                       # no crits, always hit, max damage roll
    r = battle.run([("LEER", "SPLASH"), ("CROSS_CHOP", "SPLASH")])

    hit = r.turns[1].move("player")
    assert hit.damage == expected_damage(battle.emu, hit)
    assert r.final.enemy.levels["def"] == -1
```

* **`Mon(species, level, moves, dvs=(15,15,15,15), stat_exp=(0,)*5, item=None, status=0, hp=None, stats=None, pp=None)`** takes asm constant names (`"PSYCHIC_M"`, `"SCOPE_LENS"`). Stats come from the ROM's base stats and the Gen 2 formula, unless you override some with `stats={"atk": 200}`. The player's mon shares your trainer ID, so it always obeys.
* **`battle.run(turns)`**: each turn is `(player_move, enemy_move)`, given as a move name or a slot from 0 to 3. Use `None` for the player when the game picks the move itself (locked into Rollout or Outrage, recharging, a charging move). Use `None` for the enemy to let the wild Pokémon pick at random. The run stops after the last turn, when a Pokémon faints, or when the battle ends.
* **The result**: `r.turns[i].move("player"|"enemy")` gives a `MoveUse` with `damage`, `crit`, `missed`, `type_modifier` (10 means 1x, bit 7 is STAB), `commands` (every `BattleCommand_*` that ran, in order), `executed` (False if it was fully paralyzed, asleep and so on), `hp_lost_by_target`, and `before`/`after` snapshots. `r.turns[i].residuals` holds the end-of-move burn, poison and Leech Seed damage. A snapshot side has `hp`, `max_hp`, `status`, `stats` (in battle, after stat stages and status), `unmodified`, `levels` (-6 to +6), `substatus`, `toxic_count`, `types`, `moves` and `pp`.
* **`r.start`**, **`r.final`** and **`r.turns[i].start/.end`** are snapshots at turn boundaries.

## Controlling luck

Every `BattleRandom` and `Random` call in battle is answered by `battle.rng`: a seeded PRNG by default, so the same test always plays out the same way. Rules override it for calls from a named piece of code, using the label from `pokecrystal.sym`:

```python
from harness.rng import ALWAYS, NEVER, MAX_ROLL, MIN_ROLL, roll_for_variation
battle.rng.force("BattleCommand_Critical", ALWAYS)          # every crit roll succeeds
battle.rng.force("BattleCommand_CheckHit", [ALWAYS, NEVER]) # hit, then miss, then seeded
battle.rng.force("BattleCommand_DamageVariation", roll_for_variation(230))
battle.rng.force("BattleCommand_EffectChance", ALWAYS)      # secondary effects always trigger
battle.rng.force("BattleCommand_CheckTurn", [62])           # player's full-paralysis roll (cp 25 percent)
```

Almost every chance in the engine is `roll < threshold`, so `ALWAYS` (0) makes the event happen and `NEVER` (255) stops it. `battle.rng.log` records every call with its caller and registers. For example `calls_from("BattleCommand_CheckHit")[0].b` is the accuracy the game rolled against, after stat stages, which lets a test check accuracy exactly instead of by sampling. To find the right label for a roll, run the battle once and print `[(c.caller, c.value) for c in r.rng_log]`.

## Writing a test for a change

* **Changed a move's numbers** (power, accuracy, PP, type, chance): edit its line in `MOVE_SPECS` in `test_moves.py`, or add one, and add the move to `CHANGED_MOVES`. Its data is checked against the ROM, and a battle checks that it hits for the new power. With `--baseline-rom`, every move you didn't list must be unchanged from the clean ROM, and a few control battles must play out the same.
* **Changed what an effect does** (engine code): write an effect test next to the Fury Cutter and Mega Drain examples in `test_moves.py`. Set up the smallest battle that shows the effect, force the rolls it depends on, and assert the outcome. Compare against the vanilla behaviour where you can (for example "damage doubles each hit, up to N times").
* **Changed a general mechanic** (damage formula, status, stat stages, crits, types): edit the matching `test_*.py`, and edit `harness/model.py` if the formula itself changed. The model is written from the engine code, and the damage tests compare it with the game across a spread of cases.

## Files

| File | What it checks |
| --- | --- |
| `test_harness.py` | The harness itself: stats it writes match the game's own formula, same seed means same battle |
| `test_damage.py` | Damage formula and rounding: STAB, rolls from 85 to 100%, truncation of stats over 255, tiny and huge numbers |
| `test_types.py` | Type matchups, 4x and 0.25x, immunities, key type chart entries |
| `test_status.py` | Burn, poison, Toxic, paralysis, sleep, freeze: damage, stat effects, chances, type immunities |
| `test_stat_stages.py` | Stage changes and caps, the multiplier table, stages in damage and turn order |
| `test_accuracy.py` | Accuracy threshold, hit and miss boundary, accuracy and evasion stages, Swift |
| `test_crits.py` | Crit stage per move, Focus Energy, Scope Lens, doubling, stages ignored on crits |
| `test_moves.py` | Per-move template: data, power in battle, effect examples, nothing-else-changed |
| `harness/` | `emulator.py` (boot, cache, hooks), `battle.py` (set-up, script, results), `rng.py`, `model.py` (formulas), `expect.py` |

## Limits

* Battles are wild battles with one Pokémon each. Trainer AI, switching, items used from the bag and link battles aren't covered yet.
* `expected_damage` ignores held-item boosts, Reflect and Light Screen, weather and badge boosts. The harness sets badges to 0, so badge boosts never apply.
* Text boxes are skipped and battle animations are off, so screenshots taken mid-battle may show half-drawn screens.
