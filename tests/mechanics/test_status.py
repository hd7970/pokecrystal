"""Burn, poison, Toxic, paralysis, sleep and freeze: damage, stat effects,
chances and type immunities."""
from harness.battle import BRN, FRZ, PAR, PSN, SLP_MASK, Mon
from harness.expect import expected_damage
from harness.rng import ALWAYS, NEVER


def _residual(turn, who):
    return [r for r in turn.residuals if r.who == who]


# --- burn ---------------------------------------------------------------
def test_burn_deals_one_eighth_max_hp_each_turn(battle):
    battle.player = Mon("MACHAMP", 50, ["LEER"], status=BRN)
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("LEER", "SPLASH"), ("LEER", "SPLASH")])
    max_hp = r.start.player.max_hp
    for turn in r.turns:
        assert sum(x.hp_lost for x in _residual(turn, "player")) == max_hp // 8
    assert r.final.player.hp == max_hp - 2 * (max_hp // 8)


def test_burn_halves_attack_and_physical_damage(battle):
    healthy = Mon("MACHAMP", 50, ["STRENGTH"])
    burned = Mon("MACHAMP", 50, ["STRENGTH"], status=BRN)
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    battle.player = healthy
    a = battle.run([("STRENGTH", "SPLASH")]).turns[0].move("player")
    battle.player = burned
    b = battle.run([("STRENGTH", "SPLASH")]).turns[0].move("player")
    assert b.before.player.stats["atk"] == a.before.player.stats["atk"] // 2
    assert b.damage == expected_damage(battle.emu, b)
    assert b.damage < a.damage


def test_burn_does_not_halve_special_damage(battle):
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    battle.player = Mon("ALAKAZAM", 50, ["PSYCHIC_M"])
    a = battle.run([("PSYCHIC_M", "SPLASH")]).turns[0].move("player")
    battle.player = Mon("ALAKAZAM", 50, ["PSYCHIC_M"], status=BRN)
    b = battle.run([("PSYCHIC_M", "SPLASH")]).turns[0].move("player")
    assert a.damage == b.damage


def test_ember_burn_chance_uses_move_effect_chance(battle):
    battle.player = Mon("CHARMANDER", 30, ["EMBER"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_EffectChance", ALWAYS)
    r = battle.run([("EMBER", "SPLASH")])
    assert r.final.enemy.status & BRN
    chance = battle.move_data("EMBER")["chance"]
    assert battle.rng.calls_from("BattleCommand_EffectChance")[0].value < chance

    battle.rng = battle.rng.__class__(seed=1).no_luck().force("BattleCommand_EffectChance", NEVER)
    r = battle.run([("EMBER", "SPLASH")])
    assert not r.final.enemy.status & BRN


def test_fire_types_cannot_be_burned(battle):
    battle.player = Mon("CHARMANDER", 30, ["EMBER"])
    battle.enemy = Mon("PONYTA", 30, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_EffectChance", ALWAYS)
    r = battle.run([("EMBER", "SPLASH")])
    assert r.final.enemy.status == 0


# --- poison -------------------------------------------------------------
def test_poison_deals_one_eighth_max_hp(battle):
    battle.player = Mon("SNORLAX", 50, ["SPLASH"])
    battle.enemy = Mon("RATTATA", 50, ["SPLASH"], status=PSN)
    r = battle.run([("SPLASH", "SPLASH")] * 2)
    max_hp = r.start.enemy.max_hp
    for turn in r.turns:
        assert sum(x.hp_lost for x in _residual(turn, "enemy")) == max_hp // 8


def test_toxic_damage_grows_by_one_sixteenth_each_turn(battle):
    battle.player = Mon("TENTACRUEL", 50, ["TOXIC"])
    battle.enemy = Mon("SNORLAX", 100, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("TOXIC", "SPLASH"), ("TOXIC", None), ("TOXIC", None), ("TOXIC", None)])
    step = max(1, r.start.enemy.max_hp // 16)
    lost = [sum(x.hp_lost for x in _residual(t, "enemy")) for t in r.turns]
    # Turn 1: Toxic lands after Snorlax already moved? Player is slower; find first hit.
    first = next(i for i, v in enumerate(lost) if v)
    for n, v in enumerate(lost[first:], start=1):
        assert v == n * step, (lost, step)


def test_poison_types_cannot_be_poisoned(battle):
    battle.player = Mon("TENTACRUEL", 50, ["TOXIC"])
    battle.enemy = Mon("EKANS", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("TOXIC", "SPLASH")])
    assert r.final.enemy.status == 0


# --- paralysis ----------------------------------------------------------
def test_paralysis_quarters_speed(battle):
    battle.player = Mon("JOLTEON", 50, ["SPLASH"], status=PAR)
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    r = battle.run([])
    full = battle.expected_stats(battle.player)["spd"]
    assert r.final.player.stats["spd"] == full // 4
    assert r.final.player.unmodified["spd"] == full


def test_thunder_wave_paralyzes_and_quarters_enemy_speed(battle):
    battle.player = Mon("PIKACHU", 50, ["THUNDER_WAVE"])
    battle.enemy = Mon("JOLTEON", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("THUNDER_WAVE", "SPLASH")])
    assert r.final.enemy.status & PAR
    assert r.final.enemy.stats["spd"] == r.start.enemy.stats["spd"] // 4


def test_thunder_wave_fails_on_ground_types(battle):
    battle.player = Mon("PIKACHU", 50, ["THUNDER_WAVE"])
    battle.enemy = Mon("SANDSHREW", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("THUNDER_WAVE", "SPLASH")])
    assert r.final.enemy.status == 0


def _para_turn(battle, roll):
    battle.player = Mon("PIKACHU", 50, ["TACKLE"], status=PAR)
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck().force("BattleCommand_CheckTurn", [roll])
    return battle.run([("TACKLE", "SPLASH")]).turns[0].move("player")


def test_full_paralysis_is_a_25_percent_roll(battle):
    # `cp 25 percent` (63): rolls 0-62 are fully paralyzed, 63+ act.
    assert not _para_turn(battle, 62).ran("BattleCommand_DoTurn")
    assert _para_turn(battle, 63).ran("BattleCommand_DoTurn")


# --- sleep --------------------------------------------------------------
def test_sleeping_mon_cannot_move_until_counter_runs_out(battle):
    battle.player = Mon("SNORLAX", 50, ["TACKLE"], status=3)  # 3 turns of sleep
    battle.enemy = Mon("RATTATA", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("TACKLE", "SPLASH")] * 4)
    acted = [t.move("player").ran("BattleCommand_DoTurn") for t in r.turns]
    sleep_left = [t.end.player.status & SLP_MASK for t in r.turns]
    assert sleep_left == [2, 1, 0, 0]
    # In Crystal the Pokémon attacks on the same turn it wakes up
    # (BattleCommand_CheckTurn.woke_up falls through to .not_asleep).
    assert acted == [False, False, True, True]


def test_sleep_powder_sets_sleep_counter_from_rng(battle):
    battle.player = Mon("ODDISH", 50, ["SLEEP_POWDER"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    r = battle.run([("SLEEP_POWDER", "SPLASH")])
    turns = r.final.enemy.status & SLP_MASK
    assert 1 <= turns <= 7


# --- freeze -------------------------------------------------------------
def test_frozen_mon_cannot_move_and_thaws_on_10_percent_roll(battle):
    battle.player = Mon("SNORLAX", 50, ["TACKLE"], status=FRZ)
    battle.enemy = Mon("RATTATA", 50, ["SPLASH"])
    battle.rng.no_luck().force("HandleDefrost", [NEVER, ALWAYS])
    r = battle.run([("TACKLE", "SPLASH")] * 3)
    acted = [t.move("player").ran("BattleCommand_DoTurn") for t in r.turns]
    assert r.turns[0].end.player.status & FRZ
    assert not r.turns[1].end.player.status & FRZ  # thawed between turns 2 and 3
    assert acted == [False, False, True]
