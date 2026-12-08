"""Headless PyBoy wrapper: boots the ROM once to the player's bedroom, caches
that save state, and installs the hooks the battle harness needs.

Nothing here patches the ROM file. Hooks are PyBoy breakpoints that run Python
code when the CPU reaches an address; that is how the harness picks menu
options, skips "press A" waits and feeds the battle RNG.
"""
import hashlib
import io
import logging
import os

from .constants import Constants
from .symbols import Symbols

CACHE_DIR = os.environ.get(
    "MECHANICS_CACHE", os.path.join(os.path.dirname(__file__), "..", ".cache")
)

# Frames of A-mashing that reliably reach the bedroom from power-on
# (title screen, new game, clock setup, Oak's speech, preset name).
_BOOT_PRESSES = 110
_BOOT_PRESS_GAP = 60


class Emulator:
    def __init__(self, rom_path, sym_path=None):
        from pyboy import PyBoy  # imported lazily so --help works without it

        logging.getLogger("pyboy").setLevel(logging.ERROR)
        self.rom_path = os.path.abspath(rom_path)
        self.sym_path = sym_path or os.path.splitext(self.rom_path)[0] + ".sym"
        if not os.path.exists(self.sym_path):
            raise FileNotFoundError(
                f"No symbol file at {self.sym_path}. Build with `make` (it writes "
                "pokecrystal.sym next to the ROM) or pass --sym."
            )
        self.sym = Symbols(self.sym_path)
        self.const = Constants()
        with open(self.rom_path, "rb") as f:
            self.rom_sha1 = hashlib.sha1(f.read()).hexdigest()

        self.pb = PyBoy(self.rom_path, window="null", sound_emulated=False)
        self.pb.set_emulation_speed(0)
        self.mem = self.pb.memory
        self.regs = self.pb.register_file
        self._handlers = {}  # symbol -> callable(emu)
        self._boot_state = self._load_or_make_boot_state()
        self._install_hooks()

    # ------------------------------------------------------------------ boot
    def _load_or_make_boot_state(self):
        os.makedirs(CACHE_DIR, exist_ok=True)
        path = os.path.join(CACHE_DIR, f"{self.rom_sha1}.state")
        if os.path.exists(path):
            with open(path, "rb") as f:
                data = f.read()
            self.pb.load_state(io.BytesIO(data))
            return data
        self.pb.tick(400, False)
        for i in range(_BOOT_PRESSES):
            self.pb.button("start" if i < 3 else "a", 4)
            self.pb.tick(_BOOT_PRESS_GAP, False)
        self.pb.tick(300, False)
        group, number = self.read8("wMapGroup"), self.read8("wMapNumber")
        if (group, number) == (0, 0):
            raise RuntimeError("Boot script did not reach the overworld")
        buf = io.BytesIO()
        self.pb.save_state(buf)
        data = buf.getvalue()
        with open(path, "wb") as f:
            f.write(data)
        return data

    def reset(self):
        """Return to the cached overworld state (call before each battle)."""
        self.pb.load_state(io.BytesIO(self._boot_state))

    # ----------------------------------------------------------------- hooks
    def _install_hooks(self):
        names = [
            "DelayFrame", "Random", "BattleRandom", "PromptButton",
            "WaitPressAorB_BlinkCursor", "JoyWaitAorB",
            "InitEnemyWildmon.skip_unown", "BattleTurn", "LoadBattleMenu2",
            "MoveSelectionScreen.interpret_joypad", "ParseEnemyAction.finish",
            "DoTurn", "DoMove.DoMoveEffectCommand", "ResidualDamage",
            "HandleBetweenTurnEffects", "HandleEnemyMonFaint",
            "HandlePlayerMonFaint", "ExitBattle",
        ]
        for name in names:
            bank, addr = self.sym[name]
            self.pb.hook_register(bank, addr, self._dispatch, name)

    def _dispatch(self, name):
        handler = self._handlers.get(name)
        if handler is not None:
            handler(name)

    def set_handlers(self, handlers):
        self._handlers = handlers

    # ---------------------------------------------------------------- memory
    def _addr(self, name_or_addr, offset=0):
        if isinstance(name_or_addr, str):
            bank, addr = self.sym[name_or_addr]
        else:
            bank, addr = 0, name_or_addr
        addr += offset
        if 0xD000 <= addr < 0xE000:
            return (1, addr)  # WRAMX bank 1 holds every battle/party variable
        return addr

    def read8(self, name, offset=0):
        a = self._addr(name, offset)
        return self.mem[a[0], a[1]] if isinstance(a, tuple) else self.mem[a]

    def read16(self, name, offset=0):
        """Big-endian 16-bit value, the order the battle engine stores HP/stats."""
        return (self.read8(name, offset) << 8) | self.read8(name, offset + 1)

    def read_bytes(self, name, n, offset=0):
        return [self.read8(name, offset + i) for i in range(n)]

    def write8(self, name, value, offset=0):
        a = self._addr(name, offset)
        if isinstance(a, tuple):
            self.mem[a[0], a[1]] = value & 0xFF
        else:
            self.mem[a] = value & 0xFF

    def write16(self, name, value, offset=0):
        self.write8(name, value >> 8, offset)
        self.write8(name, value, offset + 1)

    def write_bytes(self, name, data, offset=0):
        for i, b in enumerate(data):
            self.write8(name, b, offset + i)

    def rom_byte(self, bank, addr):
        return self.mem[bank if addr >= 0x4000 else 0, addr]

    def rom_table(self, symbol, index, length):
        """Row `index` (0-based) of a fixed-width ROM table at `symbol`."""
        bank, addr = self.sym[symbol]
        start = addr + index * length
        return [self.rom_byte(bank, start + i) for i in range(length)]

    # ------------------------------------------------------------------- cpu
    def current_rom_bank(self):
        return self.mem[self.sym.addr("hROMBank")]

    def stack_word(self, depth=0):
        sp = self.regs.SP + 2 * depth
        return self.mem[sp] | (self.mem[sp + 1] << 8)

    def emulate_ret(self):
        """Return from the current function right now (as if it ran `ret`)."""
        self.regs.PC = self.stack_word()
        self.regs.SP = self.regs.SP + 2

    def emulate_call(self, bank, addr):
        """Push the current PC and far-call bank:addr through FarCall_hl."""
        ret = self.regs.PC
        sp = self.regs.SP - 2
        self.mem[sp] = ret & 0xFF
        self.mem[sp + 1] = ret >> 8
        self.regs.SP = sp
        self.regs.A = bank
        self.regs.HL = addr
        self.regs.PC = self.sym.addr("FarCall_hl")

    def caller_label(self):
        """Label of the code that `call`ed the function we are hooked at."""
        ret = self.stack_word()
        bank = 0 if ret < 0x4000 else self.current_rom_bank()
        return self.sym.label_at(bank, ret - 1)

    def tick(self, frames=1):
        self.pb.tick(frames, False)

    def screenshot(self, path):
        self.pb.tick(1, True)
        self.pb.screen.image.save(path)

    def stop(self):
        self.pb.stop(save=False)
