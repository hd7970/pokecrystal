"""Type effectiveness: multipliers, immunities and dual types."""
import pytest

from harness import model
from harness.battle import Mon
from harness.expect import expected_damage

# move, defender, expected wTypeModifier without the STAB bit (10 = 1x)
MATCHUPS = [
    ("EMBER", "BULBASAUR", 20),       # Fire > Grass
    ("EMBER", "SQUIRTLE", 5),         # Fire < Water
    ("EMBER", "PARAS", 40),           # Bug/Grass: 4x
    ("WATER_GUN", "GEODUDE", 40),     # Rock/Ground: 4x
    ("THUNDERSHOCK", "GEODUDE", 0),   # Ground immune
    ("TACKLE", "GASTLY", 0),          # Normal vs Ghost
    ("EARTHQUAKE", "PIDGEY", 0),      # Flying immune to Ground
    ("PSYCHIC_M", "UMBREON", 0),      # Dark immune to Psychic (Gen 2)
    ("BITE", "GASTLY", 20),           # Dark > Ghost
    ("CONFUSION", "STEELIX", 5),      # Steel resists Psychic
    ("ICE_BEAM", "DRAGONITE", 40),    # Dragon/Flying 4x
    ("TACKLE", "SNORLAX", 10),        # neutral
]


@pytest.mark.parametrize("move,defender,expected", MATCHUPS, ids=[f"{m}-vs-{d}" for m, d, _ in MATCHUPS])
def test_type_matchup(battle, move, defender, expected):
    battle.player = Mon("MEW", 50, [move])
    battle.enemy = Mon(defender, 50, ["SPLASH"])
    battle.rng.no_luck()
    use = battle.run([(move, "SPLASH")]).turns[0].move("player")
    if expected == 0:
        assert use.missed, "an immune target must make the move miss"
        assert use.hp_lost_by_target == 0
        assert use.damage in (None, 0)
    else:
        assert use.type_modifier & 0x7F == expected
        assert use.damage == expected_damage(battle.emu, use)


def test_rom_type_chart_matches_original_crystal_for_key_entries(emu):
    """Spot-check the TypeMatchups table itself (catches an accidental edit)."""
    T = emu.const.types
    chart = {(a, d): m for a, d, m in model.type_matchups(emu) if a != "foresight"}
    assert chart[(T["FIRE"], T["GRASS"])] == 20
    assert chart[(T["WATER"], T["FIRE"])] == 20
    assert chart[(T["ELECTRIC"], T["GROUND"])] == 0
    assert chart[(T["NORMAL"], T["GHOST"])] == 0
    assert chart[(T["GHOST"], T["PSYCHIC_TYPE"])] == 20  # fixed in Gen 2
    assert chart[(T["BUG"], T["POISON"])] == 5           # fixed in Gen 2
    assert (T["POISON"], T["BUG"]) not in chart           # 2x in Gen 1, neutral since Gen 2
    assert chart[(T["ICE"], T["FIRE"])] == 5
