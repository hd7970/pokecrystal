"""Accuracy: the threshold the game rolls against, accuracy/evasion stages,
and moves that skip the roll."""
import pytest

from harness import model
from harness.battle import Mon


def _hit_rolls(battle):
    return battle.rng.calls_from("BattleCommand_CheckHit")


def test_100_percent_move_never_rolls(battle):
    battle.player = Mon("SNORLAX", 50, ["STRENGTH"])
    battle.enemy = Mon("RATTATA", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_Critical", 0xFF)
    battle.run([("STRENGTH", "SPLASH")])
    assert battle.move_data("STRENGTH")["accuracy"] == 0xFF
    assert _hit_rolls(battle) == []


@pytest.mark.parametrize("move", ["HYPNOSIS", "THUNDER", "ROCK_SLIDE", "FIRE_BLAST", "CROSS_CHOP"])
def test_threshold_is_move_accuracy(battle, move):
    battle.player = Mon("MEW", 50, [move])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_Critical", 0xFF)
    battle.run([(move, "SPLASH")])
    rolls = _hit_rolls(battle)
    assert len(rolls) == 1
    assert rolls[0].b == battle.move_data(move)["accuracy"]


def test_roll_below_threshold_hits_and_at_threshold_misses(battle):
    acc = battle.move_data("HYPNOSIS")["accuracy"]
    battle.player = Mon("HYPNO", 50, ["HYPNOSIS"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.force("BattleCommand_CheckHit", acc - 1)
    hit = battle.run([("HYPNOSIS", "SPLASH")]).turns[0].move("player")
    battle.rng = battle.rng.__class__(seed=1).force("BattleCommand_CheckHit", acc)
    miss = battle.run([("HYPNOSIS", "SPLASH")]).turns[0].move("player")
    assert not hit.missed and miss.missed


@pytest.mark.parametrize("acc_stage_moves,eva_stage_moves", [
    (1, 0), (2, 0), (6, 0), (0, 1), (0, 3), (2, 2),
])
def test_accuracy_and_evasion_stages(battle, acc_stage_moves, eva_stage_moves):
    """Enemy uses Sand-Attack (player accuracy -1) and/or Double Team (enemy
    evasion +1) before the player attacks with Tackle."""
    battle.player = Mon("SNORLAX", 50, ["TACKLE"])
    battle.enemy = Mon("MEW", 100, ["SAND_ATTACK", "DOUBLE_TEAM", "SPLASH"])
    battle.rng.force("BattleCommand_Critical", 0xFF).force("BattleCommand_CheckHit", 0)
    setup = [(None, "SAND_ATTACK")] * acc_stage_moves + [(None, "DOUBLE_TEAM")] * eva_stage_moves
    # The player has to pick something on set-up turns; use Tackle (hits always forced).
    script = [("TACKLE", m) for _, m in setup] + [("TACKLE", "SPLASH")]
    r = battle.run(script)
    last = r.turns[-1].move("player")
    acc, eva = last.before.player.levels["acc"], last.before.enemy.levels["eva"]
    assert acc == -min(acc_stage_moves, 6) and eva == min(eva_stage_moves, 6)
    want = model.accuracy_threshold(battle.move_data("TACKLE")["accuracy"], acc, eva)
    rolls = _hit_rolls(battle)
    # The final Tackle's roll is the last CheckHit roll made by the player.
    assert rolls[-1].b == want


def test_swift_never_misses_even_at_minus_six(battle):
    battle.player = Mon("SNORLAX", 50, ["SWIFT"])
    battle.enemy = Mon("MEW", 100, ["SAND_ATTACK", "SPLASH"])
    battle.rng.force("BattleCommand_Critical", 0xFF).force("BattleCommand_CheckHit", 0xFF)
    r = battle.run([("SWIFT", "SAND_ATTACK")] * 6 + [("SWIFT", "SPLASH")])
    last = r.turns[-1].move("player")
    assert last.before.player.levels["acc"] <= -5
    assert not last.missed and last.damage > 0
