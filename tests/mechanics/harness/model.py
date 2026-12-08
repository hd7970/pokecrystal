"""Reference formulas, written from the engine code, that tests compare the
emulator against. Data (base stats, move power, type chart) is read from the
ROM under test, so a balance change is picked up automatically.
"""
import math

BASE_DATA_SIZE = 32
MOVE_LENGTH = 7
STAT_MULTIPLIERS = [(25, 100), (28, 100), (33, 100), (40, 100), (50, 100), (66, 100), (1, 1),
                    (15, 10), (2, 1), (25, 10), (3, 1), (35, 10), (4, 1)]
ACCURACY_MULTIPLIERS = [(33, 100), (36, 100), (43, 100), (50, 100), (60, 100), (75, 100), (1, 1),
                        (133, 100), (166, 100), (2, 1), (233, 100), (133, 50), (3, 1)]
SPECIAL_TYPE_START = 20  # FIRE; types >= this use SpAtk/SpDef (constants/type_constants.asm)


def base_stats(emu, species_id):
    row = emu.rom_table("BaseData", species_id - 1, BASE_DATA_SIZE)
    return {
        "dex": row[0],
        "stats": {"hp": row[1], "atk": row[2], "def": row[3], "spd": row[4], "sat": row[5], "sdf": row[6]},
        "types": (row[7], row[8]),
    }


def move_data(emu, move_id):
    row = emu.rom_table("Moves", move_id - 1, MOVE_LENGTH)
    return {"anim": row[0], "effect": row[1], "power": row[2], "type": row[3],
            "accuracy": row[4], "pp": row[5], "chance": row[6]}


def type_matchups(emu):
    """TypeMatchups as a list of (attacking, defending, multiplier x10), in ROM order,
    stopping at the Foresight marker (-2) like the damage code does for non-Ghost checks."""
    bank, addr = emu.sym["TypeMatchups"]
    out, i = [], 0
    while True:
        a = emu.rom_byte(bank, addr + i)
        if a == 0xFF:
            break
        if a == 0xFE:
            out.append(("foresight", None, None))
            i += 1
            continue
        out.append((a, emu.rom_byte(bank, addr + i + 1), emu.rom_byte(bank, addr + i + 2)))
        i += 3
    return out


def _stat_exp_bonus(stat_exp):
    root = math.isqrt(stat_exp)
    if root * root < stat_exp:
        root += 1
    return min(root, 255) // 4


def calc_stats(base, level, dvs, stat_exp=(0, 0, 0, 0, 0)):
    """Gen 2 stat formula (engine/pokemon/move_mon.asm CalcMonStatC)."""
    atk, df, spd, spc = dvs
    hp_dv = ((atk & 1) << 3) | ((df & 1) << 2) | ((spd & 1) << 1) | (spc & 1)
    pairs = {"hp": (hp_dv, stat_exp[0]), "atk": (atk, stat_exp[1]), "def": (df, stat_exp[2]),
             "spd": (spd, stat_exp[3]), "sat": (spc, stat_exp[4]), "sdf": (spc, stat_exp[4])}
    out = {}
    for key, (dv, sx) in pairs.items():
        v = ((base[key] + dv) * 2 + _stat_exp_bonus(sx)) * level // 100
        out[key] = v + (level + 10 if key == "hp" else 5)
    return out


def apply_stage(stat, stage):
    """ApplyStatLevelMultiplier: stat * num / den, clamped to 1..999."""
    num, den = STAT_MULTIPLIERS[stage + 6]
    return max(1, min(999, stat * num // den))


def accuracy_threshold(move_accuracy, acc_stage, eva_stage):
    """BattleCommand_CheckHit.StatModifiers: accuracy byte after stages (no items)."""
    # Evasion stage counts as the opposite accuracy stage, applied second.
    b = move_accuracy
    for stage in (acc_stage, -eva_stage):
        num, den = ACCURACY_MULTIPLIERS[stage + 6]
        b = max(1, b * num // den)
    return min(255, b)


def _truncate(att, dfn):
    """TruncateHL_BC: scale both stats by 1/4 until they fit in a byte."""
    while att > 255 or dfn > 255:
        dfn = max(1, dfn // 4)
        att = max(1, att // 4)
    return att, dfn


def damage(emu, level, power, attack, defense, move_type, user_types, target_types,
           crit=False, roll=255, stab=None, item_boost=0):
    """Expected wCurDamage after DamageCalc, Stab (incl. type matchups) and DamageVariation.

    `roll` is the DamageVariation percentage byte (217-255). Returns
    (damage, multiplier_x10_product, immune).
    """
    attack, defense = _truncate(attack, defense)
    d = (2 * level // 5 + 2) * power * attack // defense // 50
    if item_boost:
        d = d * (100 + item_boost) // 100
    if crit:
        d = min(d * 2, 0xFFFF)
    d = min(d, 997) + 2

    if stab is None:
        stab = move_type in user_types
    if stab:
        d += d // 2

    immune, product = False, 10
    for att, dfn, mult in type_matchups(emu):
        if att == "foresight":
            continue  # only matters for Ghost immunities vs Foresight
        if att != move_type or dfn not in target_types:
            continue
        if mult == 0:
            immune = True
        product = product * mult // 10
        prod = d * mult
        if prod == 0:
            d = 0
            continue
        d = prod // 10
        if d == 0:
            d = 1
    if d >= 2:
        d = d * roll // 255
    return d, product, immune


def is_special(move_type):
    return move_type >= SPECIAL_TYPE_START
