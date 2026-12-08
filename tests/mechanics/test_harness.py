"""Checks that the harness itself is trustworthy before the mechanics tests use it."""
from harness import model
from harness.battle import Battle, Mon


def test_party_mon_enters_battle_with_requested_stats(battle):
    battle.player = Mon("MACHAMP", 50, ["KARATE_CHOP"], dvs=(12, 7, 9, 3), stat_exp=(1000, 2000, 0, 50, 65535))
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    r = battle.run([])  # stop as soon as the first turn would start
    p = r.final.player
    want = battle.expected_stats(battle.player)
    assert p.max_hp == p.hp == want["hp"]
    assert p.stats == {k: want[k] for k in ("atk", "def", "spd", "sat", "sdf")}
    assert p.level == 50 and p.species == battle.c.species["MACHAMP"]


def test_stat_formula_matches_game_generated_wild_mon(battle):
    """The game rolls the wild mon's DVs and runs CalcMonStats itself; our
    formula must agree with it before we trust it for anything else."""
    battle.player = Mon("MACHAMP", 50, ["KARATE_CHOP"])
    battle.enemy = Mon("TYRANITAR", 87, ["SPLASH"])
    for raw in ([0x00, 0x00], [0x5A, 0xC3], [0xFF, 0xFF]):
        battle.rng = battle.rng.__class__(seed=1).force("LoadEnemyMon.GenerateDVs", list(raw))
        battle.run([])
        g = battle.generated_enemy
        base = battle.base_stats("TYRANITAR")["stats"]
        assert g["stats"] == model.calc_stats(base, 87, g["dvs"]), g


def test_same_seed_same_battle(emu):
    def play(seed):
        b = Battle(emu, seed=seed)
        b.player = Mon("PIKACHU", 30, ["THUNDERSHOCK", "QUICK_ATTACK"])
        b.enemy = Mon("PIDGEY", 30, ["TACKLE", "SAND_ATTACK", "GUST"])
        r = b.run([("THUNDERSHOCK", None), ("QUICK_ATTACK", None)])
        return [(c.caller, c.value) for c in r.rng_log], r.final.player.hp, r.final.enemy.hp

    assert play(7) == play(7)


def test_enemy_gets_requested_moves_and_hp(battle):
    battle.player = Mon("MACHAMP", 50, ["KARATE_CHOP"])
    battle.enemy = Mon("SNORLAX", 40, ["SPLASH", "TACKLE"], hp=33, status=0)
    r = battle.run([])
    e = r.final.enemy
    C = battle.c
    assert e.moves == [C.moves["SPLASH"], C.moves["TACKLE"], 0, 0]
    assert e.hp == 33 and e.level == 40
