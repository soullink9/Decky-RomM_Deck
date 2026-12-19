"""The fake world the backend tests run in, built once on import.

A throwaway home folder with EmuDeck's layout, fake emulators that write save files, a fake systemctl,
a fake motion sensor and a fake RomM server; the plugin installed into it as Decky would, and loaded.
Each step module starts with `from backend.harness import *`, which brings these names (and the
standard modules imported here) in."""
import asyncio, hashlib, io, json, os, shutil, struct, subprocess, sys, tempfile, textwrap, threading, time, types, zipfile
from pathlib import Path

TESTS = Path(__file__).parent.parent  # tests/: the fake RomM and the motion client live here
sys.path.insert(0, str(TESTS))
import mock_romm as M

SRC = TESTS.parent  # the repository: copied into the fake home as if Decky had installed it
FAKE = Path(tempfile.mkdtemp(prefix="romm-deck-test-"))  # the fake home, thrown away each run
HOME = FAKE / "home/user"
PLUG = HOME / "homebrew/plugins/romm-deck"
EMU = HOME / "Games/EmuDeck/Emulation"
ROMS = EMU / "roms"

# --- plugin "installed" by Decky ---
shutil.copytree(SRC, PLUG, ignore=shutil.ignore_patterns(".git", "tests", "node_modules", "__pycache__", "build", "*.zip"))
for extra in (PLUG / "defaults").iterdir():  # Decky's build puts what's in defaults/ at the plugin's top level
    extra.rename(PLUG / extra.name)
(PLUG / "defaults").rmdir()
(HOME / "homebrew/settings/romm-deck").mkdir(parents=True)
(HOME / "homebrew/logs/romm-deck").mkdir(parents=True)

# --- EmuDeck layout (mirrors the user's settings.sh) ---
(HOME / "emudeck").mkdir(parents=True)
(HOME / "emudeck/settings.sh").write_text(textwrap.dedent(f'''\
    emulationPath="{HOME}/Games/EmuDeck"/Emulation
    romsPath="{HOME}/Games/EmuDeck"/Emulation/roms
    biosPath="{HOME}/Games/EmuDeck"/Emulation/bios
    savesPath="{HOME}/Games/EmuDeck"/Emulation/saves
    storagePath="{HOME}/Games/EmuDeck"/Emulation/storage
'''))
def link(emu, name, target):
    target.mkdir(parents=True, exist_ok=True)
    (EMU / "saves" / emu).mkdir(parents=True, exist_ok=True)
    (EMU / "saves" / emu / name).symlink_to(target)
RA = HOME / ".var/app/org.libretro.RetroArch/config/retroarch"
DOL = HOME / ".var/app/org.DolphinEmu.dolphin-emu/data/dolphin-emu"
link("retroarch", "saves", RA / "saves"); link("retroarch", "states", RA / "states")
link("dolphin", "GC", DOL / "GC"); link("dolphin", "Wii", DOL / "Wii"); link("dolphin", "StateSaves", DOL / "StateSaves")
(DOL / "Wii/title").mkdir(parents=True); (DOL / "Wii/shared2").mkdir(parents=True)
(EMU / "saves/duckstation/saves").mkdir(parents=True); (EMU / "saves/duckstation/states").mkdir(parents=True)
link("ryujinx", "saves", HOME / ".config/Ryujinx/bis/user/save"); link("ryujinx", "system", HOME / ".config/Ryujinx/system")
RYU_FP = HOME / ".var/app/io.github.ryubing.Ryujinx/config/Ryujinx"
(RYU_FP / "bis/user/save").mkdir(parents=True); (RYU_FP / "bis/user/saveMeta").mkdir(parents=True)

# Fake EmuDeck launchers: they "play" by writing save files, controlled by $PLAY
L = EMU / "tools/launchers"; L.mkdir(parents=True)
(L / "retroarch.sh").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "retroarch $@" >> "{FAKE}/calls.log"
    rom="${{@: -1}}"; base=$(basename "$rom"); base="${{base%.*}}"
    [ "$PLAY" = save ] && echo "srm-$SAVE" > "{RA}/saves/$base.srm" && echo "state-$SAVE" > "{RA}/states/$base.state1"
    if [ "$PLAY" = hold ]; then  # save, then keep playing until Steam closes the game
        echo "srm-$SAVE" > "{RA}/saves/$base.srm"; touch "{FAKE}/playing"
        sleep 30 & wait $!
    fi
    exit 0
'''))
(L / "dolphin-emu.sh").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "dolphin $vblank_mode $@" >> "{FAKE}/calls.log"
    mkdir -p "{DOL}/GC/USA/Card A" "{DOL}/Wii/title/00010000/475a4c45/data" "{DOL}/StateSaves"
    echo gci-$SAVE > "{DOL}/GC/USA/Card A/01-GZLE-gczelda.gci"
    echo wii-$SAVE > "{DOL}/Wii/title/00010000/475a4c45/data/banner.bin"
    echo sys > "{DOL}/Wii/shared2/sysconf"
    echo st-$SAVE > "{DOL}/StateSaves/GZLE01.s01"
'''))
(L / "ryujinx.sh").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "ryujinx $@" >> "{FAKE}/calls.log"
    mkdir -p "{RYU_FP}/bis/user/save/0000000000000002/0" "{RYU_FP}/bis/user/saveMeta/0000000000000002"
    echo sw-$SAVE > "{RYU_FP}/bis/user/save/0000000000000002/0/progress.dat"
    echo meta > "{RYU_FP}/bis/user/saveMeta/0000000000000002/00000001.meta"
    cp "{HOME}/.config/Ryujinx/Config.json" "{FAKE}/config-during-game.json" 2>/dev/null
    if [ -f "{FAKE}/server-active" ]; then echo yes > "{FAKE}/server-during-game"; else echo no > "{FAKE}/server-during-game"; fi
    "{sys.executable}" "{TESTS}/dsu_client.py" > "{FAKE}/motion-during-game.txt" 2>&1
'''))
(FAKE / "bin").mkdir(parents=True, exist_ok=True)  # a fake systemctl that just records what it was asked
(FAKE / "bin/systemctl").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "systemctl $@" >> "{FAKE}/systemctl.log"
    case "$2" in
      start) touch "{FAKE}/server-active" ;;
      stop) rm -f "{FAKE}/server-active" ;;
      disable) [ "$3" = --now ] && rm -f "{FAKE}/server-active" ;;
      is-active) [ -f "{FAKE}/server-active" ] && echo active || echo inactive ;;
    esac
    exit 0
'''))
(FAKE / "bin/systemctl").chmod(0o755)
os.environ["PATH"] = f"{FAKE}/bin:" + os.environ["PATH"]
# DuckStation ignores EmuDeck's folder and saves in its own; melonDS saves next to the game
(L / "duckstation.sh").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "duckstation $@" >> "{FAKE}/calls.log"
    mkdir -p "{HOME}/.local/share/duckstation/memcards"
    [ "$PLAY" = save ] && echo "mcd-$SAVE" > "{HOME}/.local/share/duckstation/memcards/Crash (USA)_1.mcd"
    exit 0
'''))
(L / "melonds.sh").write_text(textwrap.dedent(f'''\
    #!/bin/bash
    echo "melonds $@" >> "{FAKE}/calls.log"
    rom="$1"; [ "$PLAY" = save ] && echo "sav-$SAVE" > "${{rom%.*}}.sav"
    if [ "$PLAY" = busy ]; then  # meanwhile: another game arrives in the same folder, with its own save
        echo "sav-$SAVE" > "${{rom%.*}}.sav"
        echo rom > "$(dirname "$rom")/Another Game.nds"; echo other > "$(dirname "$rom")/Another Game.sav"
        echo sequel > "${{rom%.*}}_2.sav.bak"
    fi
    exit 0
'''))
(EMU / "saves/melonds/saves").mkdir(parents=True); (EMU / "saves/melonds/states").mkdir(parents=True)

for f in L.iterdir(): f.chmod(0o755)  # EmuDeck's launchers are executable

# A fake motion sensor (kernel IIO files), lying flat: 1 g on its z axis
IIO_DEV = FAKE / "iio/iio:device0"; IIO_DEV.mkdir(parents=True)
(IIO_DEV / "name").write_text("bmi323-imu\n")
for k, vals in (("accel", (0, 0, 16384)), ("anglvel", (0, 0, 0))):
    for axis, v in zip("xyz", vals): (IIO_DEV / f"in_{k}_{axis}_raw").write_text(f"{v}\n")
    (IIO_DEV / f"in_{k}_scale").write_text("0.000598550415\n" if k == "accel" else "0.001065264\n")
os.environ["ROMM_DECK_IIO"] = str(FAKE / "iio")
os.environ["ROMM_DECK_HIDRAW"] = str(FAKE / "no-hidraw")  # no Steam Deck-style controller here

# --- fake decky module, then load main.py the way Decky does ---
os.environ["HOME"] = str(HOME)
# the motion server (and everything launched from here) uses a free port, not the standard 26760, so a second test
# run on the same machine (the test and release workflows at once) can't take it; EmuDeck's fixtures follow it
DSU = M.free_udp_port()
os.environ["ROMM_DECK_DSU_PORT"] = str(DSU)
def fixture(name):
    return (TESTS / "fixtures" / name).read_bytes().replace(b"26760", str(DSU).encode())
os.environ["DECKY_USER_HOME"] = str(HOME)
events = []
decky = types.ModuleType("decky")
import logging
logging.basicConfig(level=logging.INFO, format="   log: %(message)s")
log_records = []
class _Keep(logging.Handler):
    def emit(self, record): log_records.append(record)
logging.getLogger().addHandler(_Keep())
decky.logger = logging.getLogger("decky")
async def emit(*a): events.append(a)
decky.emit = emit
sys.modules["decky"] = decky
sys.path.insert(0, str(PLUG / "py_modules"))
sys.path.insert(0, str(PLUG))
import main
from romm_deck import config, library, metadata

srv = M.serve()  # a free port, for the same reason
URL = f"http://127.0.0.1:{srv.server_port}"
P = main.Plugin()

def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        global failures
        failures += 1
failures = 0

def launch(rom_id, play="none", save="1"):
    env = {**os.environ, "PLAY": play, "SAVE": save}
    r = subprocess.run([sys.executable, str(PLUG / "bin/romm_launch.py"), str(rom_id)], env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout, r.stderr)
    return r.returncode

async def wait_downloads():
    while P.downloading:
        await asyncio.sleep(0.05)

async def popups():
    """The popups the backend sent since the last call."""
    await asyncio.sleep(0.8)  # the backend passes them on every half second
    got = [(e[1], e[2]) for e in events if e[0] == "notify"]
    events[:] = [e for e in events if e[0] != "notify"]
    return got

# A fake DMI folder (the device's maker and model), made by the controller preset step
DMI = FAKE / "dmi"

# Ryujinx's save index (imkvdb.arc): which save folder belongs to which game
RYU_SAVE_INDEX = RYU_FP / "bis/system/save/8000000000000000/0"

def save_index_entry(program, save_type, save_id):
    key = struct.pack("<Q", program) + b"\0" * 24 + bytes([save_type]) + b"\0" * 31
    value = struct.pack("<Q", save_id) + b"\0" * 56
    return b"IMEN" + struct.pack("<II", len(key), len(value)) + key + value

def write_save_index(entries):
    RYU_SAVE_INDEX.mkdir(parents=True, exist_ok=True)
    (RYU_SAVE_INDEX / "imkvdb.arc").write_bytes(b"IMKV" + struct.pack("<II", 0, len(entries)) + b"".join(entries))
