"""Stat stages: how moves change them, their caps, the multiplier table and
their effect on damage and turn order."""
import pytest

from harness import model
from harness.battle import Mon
from harness.expect import expected_damage


def test_swords_dance_raises_attack_two_stages(battle):
    battle.player = Mon("SCYTHER", 50, ["SWORDS_DANCE"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("SWORDS_DANCE", "SPLASH")] * 2)
    base_atk = r.start.player.stats["atk"]
    assert [t.end.player.levels["atk"] for t in r.turns] == [2, 4]
    assert r.final.player.stats["atk"] == model.apply_stage(base_atk, 4)
    assert r.final.player.unmodified["atk"] == base_atk


def test_stages_cap_at_plus_six(battle):
    battle.player = Mon("SCYTHER", 50, ["SWORDS_DANCE"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("SWORDS_DANCE", "SPLASH")] * 4)
    assert [t.end.player.levels["atk"] for t in r.turns] == [2, 4, 6, 6]
    assert r.turns[3].move("player").ran("BattleCommand_StatUpFailText")
    assert r.final.player.stats["atk"] == model.apply_stage(r.start.player.stats["atk"], 6)


def test_growl_lowers_enemy_attack_to_minus_six(battle):
    battle.player = Mon("SNORLAX", 50, ["GROWL"])
    battle.enemy = Mon("MACHAMP", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("GROWL", "SPLASH")] * 7)
    assert [t.end.enemy.levels["atk"] for t in r.turns] == [-1, -2, -3, -4, -5, -6, -6]
    base = r.start.enemy.stats["atk"]
    for t in r.turns:
        assert t.end.enemy.stats["atk"] == model.apply_stage(base, t.end.enemy.levels["atk"])


@pytest.mark.parametrize("move,stat,delta", [
    ("HARDEN", "def", 1), ("AGILITY", "spd", 2), ("GROWTH", "sat", 1),
    ("AMNESIA", "sdf", 2), ("DOUBLE_TEAM", "eva", 1), ("BARRIER", "def", 2),
])
def test_self_boosting_moves(battle, move, stat, delta):
    battle.player = Mon("MEW", 50, [move])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([(move, "SPLASH")])
    assert r.final.player.levels[stat] == delta
    for other, v in r.final.player.levels.items():
        if other != stat:
            assert v == 0, f"{move} also changed {other}"


def test_growth_raises_special_attack_only(battle):
    """Gen 2 split Special into two stats; Growth only raises Special Attack."""
    battle.player = Mon("ODDISH", 50, ["GROWTH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("GROWTH", "SPLASH")])
    assert r.final.player.levels["sat"] == 1
    assert r.final.player.levels["sdf"] == 0


def test_boosted_attack_used_in_damage(battle):
    battle.player = Mon("SCYTHER", 50, ["SWORDS_DANCE", "WING_ATTACK"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("WING_ATTACK", "SPLASH"), ("SWORDS_DANCE", "SPLASH"), ("WING_ATTACK", "SPLASH")])
    before, after = r.turns[0].move("player"), r.turns[2].move("player")
    assert after.damage == expected_damage(battle.emu, after)
    assert after.before.player.stats["atk"] == model.apply_stage(before.before.player.stats["atk"], 2)
    assert after.damage > before.damage


def test_agility_lets_slower_mon_move_first(battle):
    battle.player = Mon("SLOWPOKE", 50, ["AGILITY"])
    battle.enemy = Mon("RATTATA", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("AGILITY", "SPLASH")] * 3)
    order = [[m.user for m in t.moves] for t in r.turns]
    p_spd = lambda t: t.start.player.stats["spd"]
    e_spd = r.start.enemy.stats["spd"]
    for t, o in zip(r.turns, order):
        if p_spd(t) > e_spd:
            assert o[0] == "player"
        elif p_spd(t) < e_spd:
            assert o[0] == "enemy"
    assert order[0][0] == "enemy" and order[-1][0] == "player"
