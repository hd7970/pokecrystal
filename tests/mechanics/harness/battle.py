"""Set up a wild battle with chosen Pokémon, play scripted turns, read results.

    battle = Battle(emu, seed=1)
    battle.player = Mon("SCIZOR", 50, ["SWORDS_DANCE", "SLASH"])
    battle.enemy = Mon("SNORLAX", 50, ["SPLASH"])
    battle.rng.no_luck()
    result = battle.run([("SWORDS_DANCE", "SPLASH"), ("SLASH", "SPLASH")])
    hit = result.turns[1].move("player")
    assert hit.damage == ...

How it works: from the cached bedroom state the harness writes the player's
party into WRAM, sets up a wild encounter, and far-calls `StartBattle` from the
next `DelayFrame`. The wild Pokémon's struct is overwritten right after the
game builds it, so its moves, DVs, stats, HP, status and item are exactly what
the test asked for. Menus are answered by hooks (FIGHT, then the chosen move
slot), text waits are skipped, and every battle RNG call goes through
`harness.rng.Rng`.
"""
from dataclasses import dataclass, field

from . import model
from .rng import Rng

PLAYER, ENEMY = "player", "enemy"

# party_struct offsets (macros/ram.asm)
MON_SPECIES, MON_ITEM, MON_MOVES, MON_ID, MON_EXP = 0, 1, 2, 6, 8
MON_STAT_EXP, MON_DVS, MON_PP, MON_HAPPINESS, MON_LEVEL = 11, 21, 23, 27, 31
MON_STATUS, MON_HP, MON_MAXHP, MON_STATS = 32, 34, 36, 38
PARTYMON_STRUCT_LENGTH = 48
NAME_LENGTH = 11
MON_NAME_LENGTH = 11

# Status byte (constants/battle_constants.asm)
SLP_MASK, PSN, BRN, FRZ, PAR = 0b111, 1 << 3, 1 << 4, 1 << 5, 1 << 6

STAT_KEYS = ("atk", "def", "spd", "sat", "sdf")
LEVEL_KEYS = ("atk", "def", "spd", "sat", "sdf", "acc", "eva")

OPTIONS_FAST_NO_ANIM = 0b1000_0001  # BATTLE_SCENE off, TEXT_DELAY_FAST
FRAME_LIMIT = 60 * 60 * 10  # ten emulated minutes per battle is plenty


@dataclass
class Mon:
    species: str
    level: int
    moves: list
    dvs: tuple = (15, 15, 15, 15)  # atk, def, spd, spc
    stat_exp: tuple = (0, 0, 0, 0, 0)  # hp, atk, def, spd, spc
    item: str = None
    status: int = 0
    hp: int = None  # None = full
    stats: dict = None  # override any of hp/atk/def/spd/sat/sdf directly
    pp: list = None  # None = full PP from the ROM's move table
    happiness: int = 70


@dataclass
class Side:
    species: int
    level: int
    hp: int
    max_hp: int
    status: int
    item: int
    moves: list
    pp: list
    types: tuple
    stats: dict  # in-battle stats after stat stages and status (wBattleMon*/wEnemyMon*)
    unmodified: dict  # stats before stages (wPlayerStats/wEnemyStats)
    levels: dict  # stat stages, -6..+6
    substatus: list  # SubStatus1..5
    toxic_count: int
    screens: int


@dataclass
class Snapshot:
    player: Side
    enemy: Side
    weather: int

    def side(self, who):
        return self.player if who == PLAYER else self.enemy


@dataclass
class MoveUse:
    user: str
    move: int
    move_name: str
    before: Snapshot
    commands: list = field(default_factory=list)  # BattleCommand_* names that ran, in order
    damage: int = None  # wCurDamage when ApplyDamage ran (None if it never did)
    crit: bool = False
    type_modifier: int = None  # wTypeModifier at ApplyDamage (10 = neutral, bit 7 = STAB)
    missed: bool = False
    effect_failed: bool = False
    after: Snapshot = None

    @property
    def target(self):
        return ENEMY if self.user == PLAYER else PLAYER

    @property
    def executed(self):
        """False when the user never got to act (full paralysis, sleep, flinch...)."""
        return bool(self.commands)

    @property
    def hp_lost_by_target(self):
        return self.before.side(self.target).hp - self.after.side(self.target).hp

    def ran(self, command):
        return command in self.commands


@dataclass
class Turn:
    index: int
    start: Snapshot
    events: list = field(default_factory=list)  # MoveUse and ("residual", who, before, after)
    end: Snapshot = None

    @property
    def moves(self):
        return [e for e in self.events if isinstance(e, MoveUse)]

    def move(self, user):
        found = [m for m in self.moves if m.user == user]
        assert found, f"{user} did not start a move on turn {self.index}"
        return found[0]

    @property
    def residuals(self):
        return [e for e in self.events if isinstance(e, Residual)]


@dataclass
class Residual:
    who: str
    before: Snapshot
    after: Snapshot = None

    @property
    def hp_lost(self):
        return self.before.side(self.who).hp - self.after.side(self.who).hp


@dataclass
class Result:
    turns: list
    final: Snapshot
    ended_by: str  # "script_done", "faint", "battle_end"
    rng_log: list
    start: Snapshot = None


class Battle:
    def __init__(self, emu, seed=0):
        self.emu = emu
        self.c = emu.const
        self.rng = Rng(seed)
        self.player = None
        self.enemy = None
        self.enemy_types = None  # override (type1, type2) by name

    # ------------------------------------------------------------ data helpers
    def base_stats(self, species):
        return model.base_stats(self.emu, self.c.mon(species))

    def move_data(self, move):
        return model.move_data(self.emu, self.c.move(move))

    def _full_stats(self, mon):
        stats = model.calc_stats(self.base_stats(mon.species)["stats"], mon.level, mon.dvs, mon.stat_exp)
        if mon.stats:
            stats.update(mon.stats)
        return stats

    def expected_stats(self, mon):
        """Stats the harness gives `mon` (formula + any override)."""
        return self._full_stats(mon)

    def _move_ids(self, mon):
        ids = [self.c.move(m) for m in mon.moves][:4]
        return ids + [0] * (4 - len(ids))

    def _pp(self, mon, ids):
        if mon.pp is not None:
            return list(mon.pp) + [0] * (4 - len(mon.pp))
        return [self.move_data(i)["pp"] if i else 0 for i in ids]

    # -------------------------------------------------------------- set-up
    def _write_party(self):
        emu, mon = self.emu, self.player
        ids = self._move_ids(mon)
        stats = self._full_stats(mon)
        data = [0] * PARTYMON_STRUCT_LENGTH
        data[MON_SPECIES] = self.c.mon(mon.species)
        data[MON_ITEM] = self.c.item(mon.item)
        data[MON_MOVES:MON_MOVES + 4] = ids
        data[MON_ID:MON_ID + 2] = emu.read_bytes("wPlayerID", 2)  # same OT = always obeys
        for i, v in enumerate(mon.stat_exp):
            data[MON_STAT_EXP + 2 * i] = v >> 8
            data[MON_STAT_EXP + 2 * i + 1] = v & 0xFF
        a, d, s, c = mon.dvs
        data[MON_DVS] = (a << 4) | d
        data[MON_DVS + 1] = (s << 4) | c
        data[MON_PP:MON_PP + 4] = self._pp(mon, ids)
        data[MON_HAPPINESS] = mon.happiness
        data[MON_LEVEL] = mon.level
        data[MON_STATUS] = mon.status
        hp = stats["hp"] if mon.hp is None else mon.hp
        data[MON_HP], data[MON_HP + 1] = hp >> 8, hp & 0xFF
        data[MON_MAXHP], data[MON_MAXHP + 1] = stats["hp"] >> 8, stats["hp"] & 0xFF
        for i, key in enumerate(STAT_KEYS):
            data[MON_STATS + 2 * i] = stats[key] >> 8
            data[MON_STATS + 2 * i + 1] = stats[key] & 0xFF

        emu.write8("wPartyCount", 1)
        emu.write_bytes("wPartySpecies", [data[MON_SPECIES], 0xFF])
        emu.write_bytes("wPartyMon1", data)
        emu.write_bytes("wPartyMonOTs", emu.read_bytes("wPlayerName", NAME_LENGTH))
        name = [0x93, 0x84, 0x92, 0x93, 0x50]  # "TEST@"
        emu.write_bytes("wPartyMonNicknames", name + [0x50] * (MON_NAME_LENGTH - len(name)))

    def _write_enemy(self):
        """Overwrite the wild mon the game just generated."""
        emu, mon = self.emu, self.enemy
        # Keep what the game generated, so tests can check the stat formula against it.
        dv = emu.read_bytes("wEnemyMonDVs", 2)
        self.generated_enemy = {
            "dvs": (dv[0] >> 4, dv[0] & 15, dv[1] >> 4, dv[1] & 15),
            "level": emu.read8("wEnemyMonLevel"),
            "stats": dict(hp=emu.read16("wEnemyMonMaxHP"),
                          **{k: emu.read16("wEnemyMonStats", 2 * i) for i, k in enumerate(STAT_KEYS)}),
            "moves": emu.read_bytes("wEnemyMonMoves", 4),
        }
        ids = self._move_ids(mon)
        stats = self._full_stats(mon)
        emu.write8("wEnemyMonItem", self.c.item(mon.item))
        emu.write_bytes("wEnemyMonMoves", ids)
        a, d, s, c = mon.dvs
        emu.write_bytes("wEnemyMonDVs", [(a << 4) | d, (s << 4) | c])
        emu.write_bytes("wEnemyMonPP", self._pp(mon, ids))
        emu.write8("wEnemyMonHappiness", mon.happiness)
        emu.write8("wEnemyMonLevel", mon.level)
        emu.write_bytes("wEnemyMonStatus", [mon.status, 0])
        emu.write16("wEnemyMonHP", stats["hp"] if mon.hp is None else mon.hp)
        emu.write16("wEnemyMonMaxHP", stats["hp"])
        battle_stats = dict(stats)
        # Same as ApplyStatusEffectOnEnemyStats: PAR quarters speed, BRN halves attack.
        if mon.status & PAR:
            battle_stats["spd"] = max(1, battle_stats["spd"] // 4)
        if mon.status & BRN:
            battle_stats["atk"] = max(1, battle_stats["atk"] // 2)
        for i, key in enumerate(STAT_KEYS):
            emu.write16("wEnemyMonStats", battle_stats[key], 2 * i)
            emu.write16("wEnemyStats", stats[key], 2 * i)
        if self.enemy_types:
            emu.write_bytes("wEnemyMonType", [self.c.types[t] for t in self.enemy_types])

    # ------------------------------------------------------------ snapshots
    def _side(self, who):
        e = self.emu
        if who == PLAYER:
            mon, stats, lv, sub, tox, scr = ("wBattleMon", "wPlayerStats", "wPlayerStatLevels",
                                             "wPlayerSubStatus1", "wPlayerToxicCount", "wPlayerScreens")
        else:
            mon, stats, lv, sub, tox, scr = ("wEnemyMon", "wEnemyStats", "wEnemyStatLevels",
                                             "wEnemySubStatus1", "wEnemyToxicCount", "wEnemyScreens")
        return Side(
            species=e.read8(mon + "Species"),
            level=e.read8(mon + "Level"),
            hp=e.read16(mon + "HP"),
            max_hp=e.read16(mon + "MaxHP"),
            status=e.read8(mon + "Status"),
            item=e.read8(mon + "Item"),
            moves=e.read_bytes(mon + "Moves", 4),
            pp=[p & 0x3F for p in e.read_bytes(mon + "PP", 4)],
            types=tuple(e.read_bytes(mon + "Type", 2)),
            stats={k: e.read16(mon + "Stats", 2 * i) for i, k in enumerate(STAT_KEYS)},
            unmodified={k: e.read16(stats, 2 * i) for i, k in enumerate(STAT_KEYS)},
            levels={k: e.read8(lv, i) - 7 for i, k in enumerate(LEVEL_KEYS)},
            substatus=e.read_bytes(sub, 5),
            toxic_count=e.read8(tox),
            screens=e.read8(scr),
        )

    def snapshot(self):
        return Snapshot(self._side(PLAYER), self._side(ENEMY), self.emu.read8("wBattleWeather"))

    # ------------------------------------------------------------------ run
    def run(self, actions, stop_on_faint=True):
        """Play `actions`, a list of (player_move, enemy_move) per turn.

        A move is a name ("TACKLE"), a slot number (0-3), or None. None for
        the player means "the game decides" (use it while locked into
        Rollout/Hyper Beam recharge/a charging move). None for the enemy lets
        the wild Pokémon pick at random from the seeded RNG.
        Stops after the last scripted turn, when a Pokémon faints
        (stop_on_faint) or when the battle ends.
        """
        assert self.player and self.enemy, "set battle.player and battle.enemy first"
        emu = self.emu
        emu.reset()
        self._actions = list(actions)
        self._turns = []
        self._turn = None
        self._current = None
        self._residual = None
        self._done = None
        self._injected = False
        self._menu_visits = 0
        self._stop_on_faint = stop_on_faint
        self._start = None

        self._write_party()
        emu.write8("wOptions", OPTIONS_FAST_NO_ANIM)
        emu.write8("wJohtoBadges", 0)  # no badge type boosts
        emu.write8("wKantoBadges", 0)
        emu.write8("wTempWildMonSpecies", self.c.mon(self.enemy.species))
        emu.write8("wCurPartyLevel", self.enemy.level)
        emu.write8("wOtherTrainerClass", 0)
        emu.write8("wBattleType", 0)  # BATTLETYPE_NORMAL
        emu.write8("wBattleScriptFlags", 0)

        emu.set_handlers({
            "DelayFrame": self._on_delay_frame,
            "Random": self._on_random,
            "BattleRandom": self._on_battle_random,
            "PromptButton": self._skip,
            "WaitPressAorB_BlinkCursor": self._skip,
            "JoyWaitAorB": self._skip,
            "InitEnemyWildmon.skip_unown": lambda _: self._write_enemy(),
            "BattleTurn": self._on_turn_boundary,
            "LoadBattleMenu2": self._on_battle_menu,
            "MoveSelectionScreen.interpret_joypad": self._on_move_menu,
            "ParseEnemyAction.finish": self._on_enemy_choice,
            "DoTurn": self._on_do_turn,
            "DoMove.DoMoveEffectCommand": self._on_command,
            "ResidualDamage": self._on_residual,
            "HandleBetweenTurnEffects": self._on_between_turns,
            "HandleEnemyMonFaint": self._on_faint,
            "HandlePlayerMonFaint": self._on_faint,
            "ExitBattle": self._on_exit,
        })
        try:
            frames = 0
            while self._done is None:
                emu.tick(20)
                frames += 20
                if frames > FRAME_LIMIT:
                    raise TimeoutError(
                        f"battle did not finish within {FRAME_LIMIT} frames "
                        f"(turn {len(self._turns)}, injected={self._injected})")
        finally:
            emu.set_handlers({})
        final = self._final
        if self._turn is not None and self._turn.end is None:
            self._close_open_events(final)
            self._turn.end = final
        return Result(self._turns, final, self._done, self.rng.log, self._start)

    # ------------------------------------------------------------- handlers
    def _skip(self, _):
        self.emu.emulate_ret()

    def _on_delay_frame(self, _):
        if self._injected:
            return
        self._injected = True
        bank, addr = self.emu.sym["StartBattle"]
        self.emu.emulate_call(bank, addr)

    def _in_battle(self):
        return self._injected and self._done is None

    def _on_random(self, _):
        if not self._in_battle():
            return
        caller = self.emu.caller_label()
        v = self.rng.next("Random", caller, self.emu.regs, self.emu.current_rom_bank())
        self.emu.write8("hRandomAdd", self.rng.raw())
        self.emu.write8("hRandomSub", v)
        self.emu.regs.A = v
        self.emu.emulate_ret()

    def _on_battle_random(self, _):
        if not self._in_battle():
            return
        caller = self.emu.caller_label()
        self.emu.regs.A = self.rng.next("BattleRandom", caller, self.emu.regs,
                                        self.emu.current_rom_bank())
        self.emu.emulate_ret()

    def _finish(self, reason):
        if self._done is None:
            self._final = self.snapshot()
            self._done = reason

    def _close_open_events(self, snap):
        if self._current is not None:
            self._current.after = snap
            self._current = None
        if self._residual is not None:
            self._residual.after = snap
            self._residual = None

    def _on_turn_boundary(self, _):
        if self._done:
            return
        snap = self.snapshot()
        if self._start is None:
            self._start = snap
        if self._turn is not None:
            self._close_open_events(snap)
            self._turn.end = snap
        if len(self._turns) >= len(self._actions):
            self._finish("script_done")
            return
        self._turn = Turn(len(self._turns), snap)
        self._turns.append(self._turn)
        self._menu_visits = 0

    def _action(self, who):
        if self._turn is None:
            return None
        pair = self._actions[self._turn.index]
        return pair[0] if who == PLAYER else pair[1]

    def _slot(self, mon, move):
        if isinstance(move, int):
            return move
        ids = self._move_ids(mon)
        mid = self.c.move(move)
        assert mid in ids, f"{move} is not one of {mon.species}'s moves {mon.moves}"
        return ids.index(mid)

    def _on_battle_menu(self, _):
        if self._done:
            return
        self._menu_visits += 1
        if self._menu_visits > 3:
            raise RuntimeError(f"battle menu reopened {self._menu_visits} times on turn "
                               f"{self._turn.index}: is the chosen move out of PP or disabled?")
        self.emu.write8("wBattleMenuCursorPosition", 1)  # FIGHT
        self.emu.regs.F = 0  # no carry: a choice was made
        self.emu.emulate_ret()

    def _on_move_menu(self, _):
        move = self._action(PLAYER)
        if move is None:
            raise RuntimeError(f"turn {self._turn.index}: the game asked for a player move but the script has None")
        slot = self._slot(self.player, move)
        emu = self.emu
        pc = emu.regs.PC
        bank = emu.current_rom_bank()
        # Expect `ld a, 1 / ldh [hBGMapMode], a / call ScrollingMenuJoypad` here.
        assert emu.rom_byte(bank, pc) == 0x3E and emu.rom_byte(bank, pc + 4) == 0xCD
        emu.write8("wMenuCursorY", slot + 1)
        emu.regs.A = 0x01  # PAD_A
        emu.regs.PC = pc + 7

    def _on_enemy_choice(self, _):
        move = self._action(ENEMY)
        if move is None:
            return
        slot = self._slot(self.enemy, move)
        self.emu.write8("wCurEnemyMoveNum", slot)
        self.emu.regs.A = self.emu.read8("wEnemyMonMoves", slot)

    def _on_do_turn(self, _):
        if self._done or self._turn is None:
            return
        snap = self.snapshot()
        self._close_open_events(snap)
        who = PLAYER if self.emu.read8("hBattleTurn") == 0 else ENEMY
        move = self.emu.read8("wCurPlayerMove" if who == PLAYER else "wCurEnemyMove")
        self._current = MoveUse(who, move, self.c.move_names.get(move, str(move)), snap)
        self._turn.events.append(self._current)

    def _on_command(self, _):
        if self._current is None or self._done:
            return
        emu = self.emu
        name = emu.sym.label_at(emu.current_rom_bank(), emu.regs.HL) or hex(emu.regs.HL)
        self._current.commands.append(name)
        if name == "BattleCommand_ApplyDamage":
            self._current.damage = emu.read16("wCurDamage")
            self._current.crit = bool(emu.read8("wCriticalHit"))
            self._current.type_modifier = emu.read8("wTypeModifier")
        self._current.missed = bool(emu.read8("wAttackMissed"))
        self._current.effect_failed = bool(emu.read8("wEffectFailed"))

    def _on_residual(self, _):
        if self._done or self._turn is None:
            return
        snap = self.snapshot()
        if self._current is not None:
            self._current.missed = bool(self.emu.read8("wAttackMissed"))
        self._close_open_events(snap)
        who = PLAYER if self.emu.read8("hBattleTurn") == 0 else ENEMY
        self._residual = Residual(who, snap)
        self._turn.events.append(self._residual)

    def _on_between_turns(self, _):
        if self._done or self._turn is None:
            return
        self._close_open_events(self.snapshot())

    def _on_faint(self, name):
        if self._stop_on_faint:
            snap = self.snapshot()
            self._close_open_events(snap)
            if self._turn is not None:
                self._turn.end = snap
            self._finish("faint")

    def _on_exit(self, _):
        snap = self.snapshot()
        self._close_open_events(snap)
        if self._turn is not None and self._turn.end is None:
            self._turn.end = snap
        self._finish("battle_end")
