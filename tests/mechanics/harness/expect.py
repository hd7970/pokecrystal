"""Expected values for a MoveUse, worked out from the battle state the game had
just before the move. Tests compare these with what the game actually did."""
from . import model


def expected_damage(emu, use, power=None, roll=255, crit=None, move_type=None):
    """Damage `use` should have done (no held items, screens or weather)."""
    md = model.move_data(emu, use.move)
    power = md["power"] if power is None else power
    move_type = md["type"] if move_type is None else move_type
    crit = use.crit if crit is None else crit
    user, target = use.before.side(use.user), use.before.side(use.target)
    special = model.is_special(move_type)
    a_key, d_key = ("sat", "sdf") if special else ("atk", "def")
    att, dfn = user.stats[a_key], target.stats[d_key]
    # CheckDamageStatsCritical: a crit ignores stages when the target's defense
    # stage is at least the user's attack stage.
    if crit and target.levels[d_key] >= user.levels[a_key]:
        att, dfn = user.unmodified[a_key], target.unmodified[d_key]
    dmg, _, _ = model.damage(emu, user.level, power, att, dfn, move_type,
                             user.types, target.types, crit=crit, roll=roll)
    return dmg
