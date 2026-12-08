"""Damage formula and rounding: the game's damage must equal the reference
formula in harness/model.py, step for step, across a spread of cases."""
import pytest

from harness.battle import Mon
from harness.expect import expected_damage
from harness.rng import MAX_ROLL, MIN_ROLL, NEVER, ALWAYS, roll_for_variation

# attacker, level, move, defender, defender level, why the case is here
CASES = [
    ("MACHAMP", 50, "KARATE_CHOP", "SNORLAX", 50, "physical, STAB, 2x"),
    ("ALAKAZAM", 50, "PSYCHIC_M", "MACHAMP", 50, "special, STAB, 2x"),
    ("PIKACHU", 25, "THUNDERBOLT", "GYARADOS", 30, "4x (Water/Flying)"),
    ("CHARIZARD", 60, "FLAMETHROWER", "BLASTOISE", 60, "0.5x"),
    ("BUTTERFREE", 30, "CONFUSION", "STEELIX", 30, "0.5x Steel, special"),
    ("VENUSAUR", 70, "RAZOR_LEAF", "CHARIZARD", 70, "0.25x (Fire/Flying)"),
    ("RATTATA", 3, "TACKLE", "ONIX", 40, "tiny damage, minimum-damage rounding"),
    ("SNORLAX", 100, "BODY_SLAM", "CHANSEY", 100, "level 100, stats > 255 get truncated"),
    ("MEWTWO", 100, "PSYCHIC_M", "BLISSEY", 100, "huge special numbers"),
    ("GEODUDE", 15, "ROCK_THROW", "PIDGEOTTO", 18, "Rock vs Flying 2x, STAB"),
    ("MAGIKARP", 5, "TACKLE", "SNORLAX", 100, "lopsided, no STAB"),
    ("HERACROSS", 45, "MEGAHORN", "ESPEON", 45, "Bug vs Psychic, Bug STAB"),
]


def _one_hit(battle, attacker, lv, move, defender, dlv, roll=MAX_ROLL, crit=NEVER):
    battle.player = Mon(attacker, lv, [move])
    battle.enemy = Mon(defender, dlv, ["SPLASH"])
    battle.rng.force("BattleCommand_Critical", crit)
    battle.rng.force("BattleCommand_CheckHit", ALWAYS)
    battle.rng.force("BattleCommand_DamageVariation", roll)
    r = battle.run([(move, "SPLASH")])
    return r.turns[0].move("player")


@pytest.mark.parametrize("attacker,lv,move,defender,dlv,why", CASES, ids=[c[5] for c in CASES])
def test_damage_max_roll_matches_formula(battle, attacker, lv, move, defender, dlv, why):
    use = _one_hit(battle, attacker, lv, move, defender, dlv)
    assert use.damage == expected_damage(battle.emu, use, roll=255)
    assert use.hp_lost_by_target == min(use.damage, use.before.enemy.hp)


@pytest.mark.parametrize("attacker,lv,move,defender,dlv,why", CASES[:6], ids=[c[5] for c in CASES[:6]])
def test_damage_min_roll_matches_formula(battle, attacker, lv, move, defender, dlv, why):
    use = _one_hit(battle, attacker, lv, move, defender, dlv, roll=MIN_ROLL)
    assert use.damage == expected_damage(battle.emu, use, roll=217)


@pytest.mark.parametrize("percent_byte", [217, 230, 254])
def test_damage_roll_values_in_between(battle, percent_byte):
    use = _one_hit(battle, "MACHAMP", 50, "CROSS_CHOP", "TYRANITAR", 50, roll=roll_for_variation(percent_byte))
    assert use.damage == expected_damage(battle.emu, use, roll=percent_byte)


def test_damage_roll_rerolls_below_85_percent(battle):
    """Raw rolls whose rrca is below 217 are thrown away and rolled again."""
    battle.player = Mon("MACHAMP", 50, ["CROSS_CHOP"])
    battle.enemy = Mon("TYRANITAR", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_Critical", NEVER).force("BattleCommand_CheckHit", ALWAYS)
    battle.rng.force("BattleCommand_DamageVariation", [0x00, 0x10, roll_for_variation(240)])
    use = battle.run([("CROSS_CHOP", "SPLASH")]).turns[0].move("player")
    assert len(battle.rng.calls_from("BattleCommand_DamageVariation")) == 3
    assert use.damage == expected_damage(battle.emu, use, roll=240)


def test_stab_is_one_and_a_half_rounded_down(battle):
    """Same move, same stats; only the user's type changes."""
    M = Mon
    battle.player = M("RAICHU", 40, ["TACKLE"])
    battle.enemy = M("SNORLAX", 40, ["SPLASH"])
    battle.rng.no_luck()
    plain = battle.run([("TACKLE", "SPLASH")]).turns[0].move("player")
    battle.player = M("RATICATE", 40, ["TACKLE"], stats=dict(battle.expected_stats(M("RAICHU", 40, []))))
    stab = battle.run([("TACKLE", "SPLASH")]).turns[0].move("player")
    assert plain.type_modifier & 0x80 == 0 and stab.type_modifier & 0x80
    assert stab.damage == expected_damage(battle.emu, stab, roll=255)
    base_before_stab = expected_damage(battle.emu, plain, roll=255)
    assert plain.damage == base_before_stab
    assert stab.damage == base_before_stab + base_before_stab // 2
