"""Controlled RNG for battles.

Every call the game makes to `BattleRandom` or `Random` during a harness
battle is answered from here instead of from the Game Boy's divider register.
By default the answer comes from a seeded Python PRNG, so a test is
deterministic. Rules override the answer for calls made from a specific piece
of code, named by its asm label:

    rng.force("BattleCommand_Critical", NEVER)        # no critical hits
    rng.force("BattleCommand_CheckHit", ALWAYS)       # every move hits
    rng.force("BattleCommand_DamageVariation", MAX_ROLL)
    rng.force("CheckEnemyTurn", [0, 255])             # first call 0, then 255, then seeded

A rule key matches the caller's label exactly, or any local label under it
("CheckTurn" also matches "CheckTurn.no_disabled_move"). Values can be an int,
a list (used up in order, then the rule stops applying) or a function that
takes the RngCall and returns an int.

Each call is logged with the registers at the time, so a test can read the
threshold the game compared against (for example register B in CheckHit is the
accuracy out of 255).
"""
import random
from dataclasses import dataclass, field

# Handy values for "x < threshold" style rolls, which is how the battle engine
# checks almost every chance: 0 makes the event happen, 255 makes it not happen.
ALWAYS = 0x00
NEVER = 0xFF
# DamageVariation does `rrca` on the roll and retries below 217 (85%).
MAX_ROLL = 0xFF  # rrca -> 255, i.e. 100% damage
MIN_ROLL = 0xB3  # rrca -> 217, i.e. 85% damage


def roll_for_variation(percent_byte):
    """Raw RNG byte that DamageVariation turns into `percent_byte` (217-255)."""
    return ((percent_byte << 1) | (percent_byte >> 7)) & 0xFF


@dataclass
class RngCall:
    source: str  # "BattleRandom" or "Random"
    caller: str  # asm label of the calling code
    value: int
    b: int
    c: int
    d: int
    e: int
    hl: int
    bank: int
    forced: bool = False


@dataclass
class Rng:
    seed: int = 0
    rules: dict = field(default_factory=dict)
    log: list = field(default_factory=list)

    def __post_init__(self):
        self._prng = random.Random(self.seed)

    def force(self, caller, value):
        self.rules[caller] = list(value) if isinstance(value, (list, tuple)) else value
        return self

    def no_luck(self):
        """Common baseline for damage tests: no crits, always hit, max damage roll."""
        self.force("BattleCommand_Critical", NEVER)
        self.force("BattleCommand_CheckHit", ALWAYS)
        self.force("BattleCommand_DamageVariation", MAX_ROLL)
        return self

    def _rule_for(self, caller):
        if caller is None:
            return None
        for key in (caller, caller.split(".", 1)[0]):
            if key in self.rules:
                return key
        return None

    def next(self, source, caller, regs, bank):
        key = self._rule_for(caller)
        value, forced = None, False
        call = RngCall(source, caller, 0, regs.B, regs.C, regs.D, regs.E, regs.HL, bank)
        if key is not None:
            rule = self.rules[key]
            if isinstance(rule, list):
                if rule:
                    value = rule.pop(0)
                    forced = True
            elif callable(rule):
                value = rule(call)
                forced = value is not None
            else:
                value, forced = rule, True
        if value is None:
            value = self._prng.randrange(256)
        call.value, call.forced = value & 0xFF, forced
        self.log.append(call)
        return call.value

    def raw(self):
        return self._prng.randrange(256)

    def calls_from(self, caller):
        return [c for c in self.log if c.caller == caller or c.caller.startswith(caller + ".")]
