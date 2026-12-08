"""Per-move tests. COPY THIS PATTERN when a PR changes a move.

Three layers, from cheapest to most thorough:

1. MOVE_SPECS: one line per move whose numbers matter. The data test checks
   the ROM's move table matches the line, and the battle test checks the move
   really hits for that power in a fight (so a power change that the engine
   ignores, or a typo in another column, is caught).
2. A purpose-written effect test (see the Fury Cutter and Mega Drain tests
   below) for anything the effect code does: doubling, draining, stat
   changes, status chances. A PR that edits engine code for a move needs one.
3. Nothing-else-changed checks: with --baseline-rom pointing at an unmodified
   build, every move not named in CHANGED_MOVES must have the same data as
   the baseline, and a set of control battles must play out identically.

When your PR changes a move: update (or add) its line in MOVE_SPECS, add it
to CHANGED_MOVES, and if the effect code changed, update or add an effect
test. Values below are this branch's (balance mod); comments give the originals.
"""
from dataclasses import dataclass

import pytest

from harness import model
from harness.battle import BRN, Battle, Mon
from harness.expect import expected_damage
from harness.rng import ALWAYS, MAX_ROLL, NEVER


@dataclass
class MoveSpec:
    move: str
    power: int
    type: str
    accuracy: int  # percent, as written in data/moves/moves.asm
    pp: int
    effect: str
    chance: int = 0  # percent
    attacker: str = "MEW"  # Pokémon that uses it in the battle check
    defender: str = "SNORLAX"  # takes the hit; pick one that isn't immune
    damage_check: bool = True  # False for moves whose damage isn't the formula (multi-hit, OHKO...)


MOVE_SPECS = [
    MoveSpec("TACKLE", 35, "NORMAL", 95, 35, "EFFECT_NORMAL_HIT"),
    MoveSpec("EMBER", 40, "FIRE", 100, 25, "EFFECT_BURN_HIT", chance=10),
    MoveSpec("THUNDERBOLT", 95, "ELECTRIC", 100, 15, "EFFECT_PARALYZE_HIT", chance=10),
    MoveSpec("WING_ATTACK", 60, "FLYING", 100, 35, "EFFECT_NORMAL_HIT"),
    MoveSpec("SWORDS_DANCE", 0, "NORMAL", 100, 30, "EFFECT_ATTACK_UP_2", damage_check=False),
    # Balance mod: move buffs (PR 2). Original values in the comments.
    MoveSpec("BIND", 15, "NORMAL", 85, 20, "EFFECT_TRAP_TARGET"),  # acc 75
    MoveSpec("WRAP", 15, "NORMAL", 90, 20, "EFFECT_TRAP_TARGET"),  # acc 85
    MoveSpec("TWINEEDLE", 40, "BUG", 100, 20, "EFFECT_POISON_MULTI_HIT", chance=20,
             damage_check=False),  # 25 power
    MoveSpec("PIN_MISSILE", 25, "BUG", 95, 20, "EFFECT_MULTI_HIT", damage_check=False),  # 14/85
    MoveSpec("MEGA_DRAIN", 50, "GRASS", 100, 15, "EFFECT_LEECH_HIT"),  # 40/100/10
    MoveSpec("FIRE_SPIN", 35, "FIRE", 85, 15, "EFFECT_TRAP_TARGET"),  # 15/70
    MoveSpec("LICK", 30, "GHOST", 100, 30, "EFFECT_PARALYZE_HIT", chance=30,
             defender="MACHAMP"),  # 20 power; Snorlax is immune to Ghost
    MoveSpec("SMOG", 30, "POISON", 70, 20, "EFFECT_POISON_HIT", chance=40),  # 20 power
    MoveSpec("CLAMP", 35, "WATER", 85, 10, "EFFECT_TRAP_TARGET"),  # acc 75
    MoveSpec("LEECH_LIFE", 60, "BUG", 100, 15, "EFFECT_LEECH_HIT"),  # 20 power
    MoveSpec("ZAP_CANNON", 120, "ELECTRIC", 50, 5, "EFFECT_PARALYZE_HIT", chance=100),  # 100 power
    MoveSpec("GIGA_DRAIN", 75, "GRASS", 100, 10, "EFFECT_LEECH_HIT"),  # 60/100/5
    MoveSpec("FURY_CUTTER", 20, "BUG", 95, 20, "EFFECT_FURY_CUTTER"),  # 10 power
    MoveSpec("ANCIENTPOWER", 60, "ROCK", 100, 10, "EFFECT_ALL_UP_HIT", chance=10),  # 5 PP
    MoveSpec("ROCK_SMASH", 40, "FIGHTING", 100, 15, "EFFECT_DEFENSE_DOWN_HIT", chance=50),  # 20 power
    MoveSpec("WHIRLPOOL", 35, "WATER", 85, 15, "EFFECT_TRAP_TARGET"),  # 15/70
]

# Moves this branch intentionally changes. Everything else must match the
# baseline ROM byte for byte (checked only when --baseline-rom is given).
CHANGED_MOVES = {
    "BIND", "WRAP", "TWINEEDLE", "PIN_MISSILE", "MEGA_DRAIN", "FIRE_SPIN", "LICK", "SMOG",
    "CLAMP", "LEECH_LIFE", "ZAP_CANNON", "GIGA_DRAIN", "FURY_CUTTER", "ANCIENTPOWER",
    "ROCK_SMASH", "WHIRLPOOL",
}

# Fury Cutter: how many times the damage can double. Vanilla caps at 16x (4
# doublings); the balance mod doubles base power to 20 and caps at 8x (3
# doublings), so the ceiling stays 160 power.
FURY_CUTTER_MAX_DOUBLINGS = 3


def _pct(p):
    return p * 0xFF // 100  # the `percent` macro


@pytest.mark.parametrize("spec", MOVE_SPECS, ids=[s.move for s in MOVE_SPECS])
def test_move_data(emu, spec):
    C = emu.const
    got = model.move_data(emu, C.moves[spec.move])
    want = {"anim": C.moves[spec.move], "effect": C.effects[spec.effect], "power": spec.power,
            "type": C.types[spec.type], "accuracy": _pct(spec.accuracy), "pp": spec.pp,
            "chance": _pct(spec.chance)}
    assert got == want


@pytest.mark.parametrize("spec", [s for s in MOVE_SPECS if s.damage_check and s.power],
                         ids=[s.move for s in MOVE_SPECS if s.damage_check and s.power])
def test_move_hits_for_spec_power(battle, spec):
    battle.player = Mon(spec.attacker, 50, [spec.move])
    battle.enemy = Mon(spec.defender, 50, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_EffectChance", NEVER)
    use = battle.run([(spec.move, "SPLASH")]).turns[0].move("player")
    assert use.damage == expected_damage(battle.emu, use, power=spec.power)


# ---------------------------------------------------------------- effects
@pytest.mark.parametrize("move", ["MEGA_DRAIN", "GIGA_DRAIN", "LEECH_LIFE"])
def test_drain_moves_heal_half_the_damage(battle, move):
    """The buffed drain moves still heal half the (larger) damage dealt."""
    battle.player = Mon("BELLSPROUT", 50, [move], hp=10)
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    use = battle.run([(move, "SPLASH")]).turns[0].move("player")
    healed = use.after.player.hp - use.before.player.hp
    assert use.damage > 0
    assert healed == min(max(1, use.damage // 2), use.before.player.max_hp - use.before.player.hp)


def test_fury_cutter_doubles_each_consecutive_hit_up_to_cap(battle):
    battle.player = Mon("SCYTHER", 30, ["FURY_CUTTER"])
    battle.enemy = Mon("SNORLAX", 100, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("FURY_CUTTER", "SPLASH")] * (FURY_CUTTER_MAX_DOUBLINGS + 3))
    hits = [t.move("player") for t in r.turns]
    base = expected_damage(battle.emu, hits[0])
    for n, hit in enumerate(hits):
        assert hit.damage == base * 2 ** min(n, FURY_CUTTER_MAX_DOUBLINGS), f"hit {n + 1}"


def test_fury_cutter_levels_off_at_fourth_use(battle):
    """Balance mod: 20 power doubling 3 times (20/40/80/160), then stays at 160.

    Vanilla went 10/20/40/80/160 and peaked on the fifth use."""
    battle.player = Mon("SCYTHER", 30, ["FURY_CUTTER"])
    battle.enemy = Mon("SNORLAX", 100, ["SPLASH"])
    battle.rng.no_luck()
    d = [t.move("player").damage for t in battle.run([("FURY_CUTTER", "SPLASH")] * 6).turns]
    assert d[1] == 2 * d[0] and d[2] == 4 * d[0] and d[3] == 8 * d[0]
    assert d[3] == d[4] == d[5]


def test_fury_cutter_resets_after_a_miss(battle):
    battle.player = Mon("SCYTHER", 30, ["FURY_CUTTER"])
    battle.enemy = Mon("SNORLAX", 100, ["SPLASH"])
    battle.rng.force("BattleCommand_Critical", NEVER).force("BattleCommand_DamageVariation", MAX_ROLL)
    battle.rng.force("BattleCommand_CheckHit", [ALWAYS, ALWAYS, NEVER, ALWAYS])
    r = battle.run([("FURY_CUTTER", "SPLASH")] * 4)
    d = [t.move("player").damage for t in r.turns]
    assert r.turns[2].move("player").missed
    assert d[3] == d[0] and d[1] == 2 * d[0]


def test_ember_burns_when_effect_roll_succeeds(battle):
    battle.player = Mon("CHARMANDER", 30, ["EMBER"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_EffectChance", ALWAYS)
    assert battle.run([("EMBER", "SPLASH")]).final.enemy.status & BRN


def test_rock_smash_lowers_defense_on_effect_roll(battle):
    battle.player = Mon("MACHOP", 30, ["ROCK_SMASH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_EffectChance", ALWAYS)
    assert battle.run([("ROCK_SMASH", "SPLASH")]).final.enemy.levels["def"] == -1


# ------------------------------------------------ nothing else changed
def test_unlisted_moves_match_baseline(emu, baseline_emu):
    C = emu.const
    changed = []
    for move_id in range(1, C.moves["BEAT_UP"] + 1):
        name = C.move_names[move_id]
        if name in CHANGED_MOVES:
            continue
        if model.move_data(emu, move_id) != model.move_data(baseline_emu, move_id):
            changed.append(name)
    assert not changed, f"moves changed but not listed in CHANGED_MOVES: {changed}"


CONTROL_BATTLES = [
    (Mon("MACHAMP", 50, ["CROSS_CHOP", "LEER"]), Mon("SNORLAX", 50, ["BODY_SLAM", "REST"])),
    (Mon("ALAKAZAM", 60, ["PSYCHIC_M", "THUNDERPUNCH"]), Mon("GYARADOS", 60, ["SURF", "BITE"])),
    (Mon("TYRANITAR", 70, ["CRUNCH", "EARTHQUAKE"]), Mon("SKARMORY", 70, ["DRILL_PECK", "STEEL_WING"])),
]


@pytest.mark.parametrize("pair", CONTROL_BATTLES, ids=[p[0].species for p in CONTROL_BATTLES])
def test_control_battle_same_as_baseline(emu, baseline_emu, pair):
    """A short seeded fight with unchanged moves plays out the same in both ROMs."""
    def play(e):
        b = Battle(e, seed=99)
        b.player, b.enemy = pair
        r = b.run([(pair[0].moves[i % 2], None) for i in range(3)])
        return [(m.user, m.move_name, m.damage, m.crit, m.missed) for t in r.turns for m in t.moves]

    names = {m for mon in pair for m in mon.moves}
    if names & CHANGED_MOVES:
        pytest.skip("uses a changed move")
    assert play(emu) == play(baseline_emu)
