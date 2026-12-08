"""Critical hits: chance by crit stage, damage doubling, and stat stages
being ignored on a crit."""
import pytest

from harness.battle import Mon
from harness.expect import expected_damage
from harness.rng import ALWAYS, MAX_ROLL, NEVER


def _crit_threshold(battle):
    """Byte the game compared the crit roll with (CriticalHitChances[stage])."""
    call = battle.rng.calls_from("BattleCommand_Critical")[-1]
    return battle.emu.rom_byte(call.bank, call.hl)


def _chances(battle):
    bank, addr = battle.emu.sym["CriticalHitChances"]
    return [battle.emu.rom_byte(bank, addr + i) for i in range(7)]


@pytest.mark.parametrize("move,stage", [("TACKLE", 0), ("SLASH", 2), ("KARATE_CHOP", 2), ("CROSS_CHOP", 2)])
def test_crit_stage_by_move(battle, move, stage):
    battle.player = Mon("MEW", 50, [move])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_Critical", NEVER)
    battle.run([(move, "SPLASH")])
    assert _crit_threshold(battle) == _chances(battle)[stage]


def test_vanilla_crit_table(battle):
    """CriticalHitChances in original Crystal: 17, 32, 64, 85, 128, 128, 128 out of 256."""
    assert _chances(battle) == [17, 32, 64, 85, 128, 128, 128]


def test_focus_energy_adds_one_stage(battle):
    battle.player = Mon("MEW", 50, ["FOCUS_ENERGY", "SLASH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_Critical", NEVER)
    battle.run([("FOCUS_ENERGY", "SPLASH"), ("SLASH", "SPLASH")])
    # Slash (+2) with Focus Energy (+1) = stage 3.
    assert _crit_threshold(battle) == _chances(battle)[3]


def test_scope_lens_adds_one_stage(battle):
    battle.player = Mon("MEW", 50, ["TACKLE"], item="SCOPE_LENS")
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_Critical", NEVER)
    battle.run([("TACKLE", "SPLASH")])
    assert _crit_threshold(battle) == _chances(battle)[1]


def test_crit_doubles_damage(battle):
    battle.player = Mon("MACHAMP", 50, ["STRENGTH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_DamageVariation", MAX_ROLL)
    battle.rng.force("BattleCommand_Critical", ALWAYS)
    crit = battle.run([("STRENGTH", "SPLASH")]).turns[0].move("player")
    assert crit.crit
    assert crit.damage == expected_damage(battle.emu, crit)
    no_crit_damage = expected_damage(battle.emu, crit, crit=False)
    assert crit.damage > no_crit_damage


def test_crit_ignores_attacker_drop_when_defense_not_lower(battle):
    """After Growl (-1 Atk) a crit uses the unmodified Attack stat."""
    battle.player = Mon("MACHAMP", 50, ["STRENGTH"])
    battle.enemy = Mon("SNORLAX", 50, ["GROWL", "SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_DamageVariation", MAX_ROLL)
    battle.rng.force("BattleCommand_Critical", [NEVER, ALWAYS])
    r = battle.run([("STRENGTH", "GROWL"), ("STRENGTH", "SPLASH")])
    crit = r.turns[1].move("player")
    assert crit.before.player.levels["atk"] == -1 and crit.crit
    assert crit.damage == expected_damage(battle.emu, crit)
    # Same numbers as an unboosted, un-dropped attacker.
    first = r.turns[0].move("player")
    assert crit.damage == expected_damage(battle.emu, first, crit=True)


def test_crit_keeps_stages_when_attacker_is_boosted(battle):
    """After Swords Dance (+2) vs Def 0, the crit keeps the boosted Attack."""
    battle.player = Mon("MACHAMP", 50, ["SWORDS_DANCE", "STRENGTH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", ALWAYS).force("BattleCommand_DamageVariation", MAX_ROLL)
    battle.rng.force("BattleCommand_Critical", ALWAYS)
    r = battle.run([("SWORDS_DANCE", "SPLASH"), ("STRENGTH", "SPLASH")])
    crit = r.turns[1].move("player")
    assert crit.before.player.levels["atk"] == 2 and crit.crit
    assert crit.damage == expected_damage(battle.emu, crit)
    boosted_atk = crit.before.player.stats["atk"]
    assert boosted_atk > crit.before.player.unmodified["atk"]
