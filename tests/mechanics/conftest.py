import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

from harness.battle import Battle  # noqa: E402
from harness.emulator import Emulator  # noqa: E402


def pytest_addoption(parser):
    parser.addoption("--rom", default=os.path.join(REPO, "pokecrystal.gbc"),
                     help="ROM to test (default: pokecrystal.gbc at the repo root)")
    parser.addoption("--sym", default=None, help="symbol file (default: ROM path with .sym)")
    parser.addoption("--baseline-rom", default=None,
                     help="unmodified ROM for 'nothing else changed' checks (needs its .sym next to it)")


@pytest.fixture(scope="session")
def emu(request):
    rom = request.config.getoption("--rom")
    if not os.path.exists(rom):
        pytest.exit(f"ROM not found: {rom} (run `make` first or pass --rom)", returncode=2)
    e = Emulator(rom, request.config.getoption("--sym"))
    yield e
    e.stop()


@pytest.fixture(scope="session")
def baseline_emu(request):
    rom = request.config.getoption("--baseline-rom")
    if not rom:
        pytest.skip("needs --baseline-rom")
    e = Emulator(rom)
    yield e
    e.stop()


@pytest.fixture
def battle(emu):
    """A fresh Battle with a fixed seed. Set .player/.enemy, then .run(...)."""
    return Battle(emu, seed=12345)


@pytest.fixture
def C(emu):
    return emu.const
