"""Load an rgblink .sym file: name -> (bank, addr), and (bank, addr) -> nearest label."""
import bisect


class Symbols:
    def __init__(self, path):
        self.by_name = {}
        self._rom_banks = {}  # bank -> (sorted addrs, names)
        rom = {}
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.split(";", 1)[0].strip()
                if not line or ":" not in line.split(" ", 1)[0]:
                    continue
                loc, name = line.split(" ", 1)
                bank_s, addr_s = loc.split(":")
                bank, addr = int(bank_s, 16), int(addr_s, 16)
                self.by_name.setdefault(name, (bank, addr))
                if addr < 0x8000:
                    rom.setdefault(bank, []).append((addr, name))
        for bank, entries in rom.items():
            entries.sort()
            self._rom_banks[bank] = ([a for a, _ in entries], [n for _, n in entries])

    def __getitem__(self, name):
        return self.by_name[name]

    def addr(self, name):
        return self.by_name[name][1]

    def bank(self, name):
        return self.by_name[name][0]

    def label_at(self, bank, addr):
        """Name of the closest label at or before bank:addr (ROM only)."""
        if addr < 0x4000:
            bank = 0
        addrs, names = self._rom_banks.get(bank, ([], []))
        i = bisect.bisect_right(addrs, addr) - 1
        if i < 0:
            return None
        # Several labels can share an address; prefer the last (most specific) one.
        return names[i]
