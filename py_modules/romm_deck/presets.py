"""Controller presets: per platform, off unless turned on. Each one changes a few emulator settings
while a game runs: in the emulator's settings files, put back when it closes (also after a crash or
power-off), or on the emulator's command line, which only lasts as long as the emulator runs.

On a ROG Ally / Xbox Ally (X), "motion" presets:
  Switch (Ryujinx), Wii U (Cemu) and 3DS (Azahar) read motion from the plugin's own motion server
  (motion.py), which reads the Ally's motion itself (EmuDeck's Steam Deck motion server can't see
  it under InputPlumber). EmuDeck already points Cemu and Azahar at that address; the preset only
  sets it where it isn't. The motion is calibrated once from the game page (motion.calibrate).
On any device:
  Wii (Dolphin): use real Wii Remotes for all four players instead of emulated ones, and say whether
  Dolphin can use a Wii Remote sensor on USB (a DolphinBar in mode 4). Given on Dolphin's command
  line, since EmuDeck's launcher rewrites the same settings in Dolphin's files.

Every change to a file is recorded first (settings/controller-backup.json), and after the game a setting is
only put back if it still has the preset's value, so a change you make in the emulator is kept.

To add a device: an entry in DEVICES. To add a platform: an entry in a "presets" list, with a
plan() that says which settings to change, or args() for the emulator's command line.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import config, ini, motion, procs
from .library import RYUJINX_CONFIGS

DMI = Path("/sys/class/dmi/id")  # the firmware's maker/model strings, for recognising the device
MOTION_SERVER = config.PLUGIN_DIR / "bin" / "romm_motion.py"
BACKUP = "controller-backup"  # settings/controller-backup.json while a preset is applied
STATUS = "controller-status"  # how the last game with a preset went, for the game page
# EmuDeck's Steam Deck motion server (SteamDeckGyroDSU), if the user installed it. It can't see
# the Ally's motion under InputPlumber, but while it runs it holds the motion port (26760), so it's
# paused for the length of a game that needs our server, then started again.
DECK_MOTION_SERVICE = "sdgyrodsu.service"

H, FP = config.HOME, config.HOME / ".var/app"  # home, and where flatpak apps keep their settings
CEMU_PROFILES = [H / ".config/Cemu/controllerProfiles/controller0.xml",
                 H / ".local/share/Cemu/controllerProfiles/controller0.xml",
                 FP / "info.cemu.Cemu/data/cemu/controllerProfiles/controller0.xml"]
AZAHAR_CONFIGS = [H / ".config/azahar-emu/qt-config.ini",
                  FP / "io.github.azahar.Azahar/config/azahar-emu/qt-config.ini"]

# What each emulator's setting looks like when it reads motion from our server (DSU, a.k.a. "CemuHook",
# the standard way emulators take motion from another program over UDP)
DSU_MOTION = {  # Ryujinx: a player's whole "motion" block
    "motion_backend": "CemuHook", "slot": 0, "alt_slot": 0, "mirror_input": False,
    "dsu_server_host": motion.HOST, "dsu_server_port": motion.PORT,
    "sensitivity": 100, "gyro_deadzone": 1, "enable_motion": True,
}
CEMU_DSU = f"""	<controller>
		<api>DSUController</api>
		<uuid>0</uuid>
		<display_name>RomM Deck motion</display_name>
		<motion>true</motion>
		<ip>{motion.HOST}</ip>
		<port>{motion.PORT}</port>
		<mappings />
	</controller>
"""
AZAHAR_DSU = "engine:cemuhookudp"  # Azahar: a profile's motion_device (address and port default to ours)
REAL_WIIMOTE = "2"  # Dolphin's [WiimoteN] Source: 0 none, 1 emulated, 2 real
# Dolphin talks to Wii Remotes on USB (a Mayflash DolphinBar in mode 4) through their raw HID device files.
# The kernel lists each one under /sys/class/hidraw with its bus and USB ids; the file itself is /dev/hidrawN.
HIDRAW, DEV = Path("/sys/class/hidraw"), Path("/dev")
USB_BUS = "0003"  # the bus number in HID_ID (Bluetooth is 0005)
WII_REMOTE_IDS = ("0000057E:00000306", "0000057E:00000330")  # Nintendo's ids: Wii Remote, Wii Remote Plus
# A game's own Dolphin settings (its Properties in Dolphin, kept as GameSettings/<game id>.ini) rank above the
# command line, so a [Controls] WiimoteSourceN there decides that remote whatever the preset says.
DOLPHIN_GAME_SETTINGS = [FP / "org.DolphinEmu.dolphin-emu/data/dolphin-emu/GameSettings",
                         H / ".local/share/dolphin-emu/GameSettings"]


# ---------- what each preset changes ----------

def _ryujinx_motion():
    """Ryujinx player 1 and handheld: motion from the plugin's motion server."""
    changes = []
    for path in RYUJINX_CONFIGS:
        cfg = _load_json(path)
        for i, entry in enumerate((cfg or {}).get("input_config") or []):
            if entry.get("player_index") in ("Player1", "Handheld"):
                changes.append(_change("ryujinx", path, i, entry.get("motion"), DSU_MOTION))
    return changes


def _cemu_motion():
    """Cemu player 1: add a motion source at 127.0.0.1:26760, unless it already reads one there
    (EmuDeck's profile does)."""
    changes = []
    for path in CEMU_PROFILES:
        if path.is_file() and not _cemu_has_dsu(path):
            changes.append(_change("cemu", path, None, None, CEMU_DSU))
    return changes


def _azahar_motion():
    """Azahar, every controller profile: motion from 127.0.0.1:26760 (EmuDeck already sets this)."""
    changes = []
    for path in AZAHAR_CONFIGS:
        if not path.is_file():
            continue
        size = ini.get_value(path, "Controls", "profiles\\size") or "1"
        profiles = int(size) if size.isdigit() else 1
        for n in range(1, profiles + 1):
            key = f"profiles\\{n}\\motion_device"
            current = ini.get_value(path, "Controls", key)
            # Qt's settings files mark a value still at its default with key\default=true, and Azahar
            # then ignores the value written next to it, so that flag has to be cleared as well.
            default = ini.get_value(path, "Controls", key + "\\default")
            if current is None or AZAHAR_DSU not in current or default == "true":
                changes.append(_change("ini", path, ["Controls", key], current, AZAHAR_DSU))
                changes.append(_change("ini", path, ["Controls", key + "\\default"], default, "false"))
    return changes


def _dolphin_real_wiimotes_args():
    """Dolphin: all four Wii Remotes real (not emulated), and keep looking for them, so pressing 1+2
    on a remote connects it.

    These go on Dolphin's command line (-C <file>.<section>.<key>=<value>), not into its settings files:
    EmuDeck's launcher rewrites every [WiimoteN] Source in WiimoteNew.ini to "emulated" (its controller
    AutoMap) just before it starts Dolphin, which undid the same change made in the file. Settings given
    with -C sit above the files for that run only and Dolphin never saves them, so there's nothing to
    put back afterwards. (Only a game's own Dolphin settings, GameSettings/<id>.ini, rank higher.)

    The last three switch on Dolphin's own Wii Remote messages (which remotes it found, and why it couldn't
    open one), written to its console, which is the game's launch log. _dolphin_check reads them back. They
    last for this run only too: Dolphin keeps log settings given this way out of Logger.ini."""
    args = []
    for n in range(1, 5):
        args += ["-C", f"Wiimote.Wiimote{n}.Source={REAL_WIIMOTE}"]
    args += ["-C", "Dolphin.Core.WiimoteContinuousScanning=True"]
    # With Bluetooth passthrough on, Dolphin hands a real Bluetooth adapter to the game and ignores every
    # Source above, so it's switched off for this run.
    args += ["-C", "Dolphin.BluetoothPassthrough.Enabled=False"]
    args += ["-C", "Logger.Logs.Wiimote=True", "-C", "Logger.Options.WriteToConsole=True",
             "-C", "Logger.Options.Verbosity=3"]  # 3: notices, errors and warnings
    return args


def _usb_wii_remote_slots():
    """The Wii Remote slots on USB, as [(their device file, whether Dolphin can open it)].

    A DolphinBar only shows up as Wii Remotes in mode 4; in modes 1-3 it's a mouse, keyboard or gamepad,
    and Dolphin then has no real remote to connect, so the game gets nothing from it. Remotes on Bluetooth
    don't appear here: Dolphin finds those itself."""
    try:
        entries = sorted(HIDRAW.iterdir())
    except OSError:
        return []  # no raw HID devices at all
    slots = []
    for entry in entries:
        ids = ""
        for line in _read(entry / "device" / "uevent").splitlines():
            if line.startswith("HID_ID="):
                ids = line[len("HID_ID="):].upper()
        bus, _, device_ids = ids.partition(":")
        if bus != USB_BUS or device_ids not in WII_REMOTE_IDS:
            continue
        # Dolphin runs as this same user, so it can open the file exactly when this process can
        device = DEV / entry.name
        slots.append((device, os.access(device, os.R_OK | os.W_OK)))
    return slots


def _usb_wii_remotes():
    """The Wii Remote slots on USB: (how many Dolphin can open, how many it can't)."""
    slots = _usb_wii_remote_slots()
    usable = sum(1 for _, openable in slots if openable)
    return usable, len(slots) - usable


def _game_settings_overrides():
    """The games whose own Dolphin settings choose their Wii Remotes, which wins over the command line:
    [their GameSettings file names], for those that set any remote to something other than real."""
    found = []
    for folder in DOLPHIN_GAME_SETTINGS:
        try:
            files = sorted(folder.glob("*.ini"))
        except OSError:
            continue
        for path in files:
            sources = [ini.get_value(path, "Controls", f"WiimoteSource{n}") for n in range(4)]
            if any(s is not None and s.strip() != REAL_WIIMOTE for s in sources):
                config.log.warning("Dolphin game settings %s choose the Wii Remotes themselves: %s", path, sources)
                found.append(path.name)
    return found


def _wii_remotes_running():
    """What the popup and the game page say during a Wii game: whether Dolphin can use a Wii Remote sensor
    on USB, so a remote that doesn't connect has a reason next to it."""
    overrides = _game_settings_overrides()
    if overrides:
        return ("but Dolphin's own settings for " + ", ".join(overrides) + " choose emulated remotes, which "
                "wins: clear Wii Remote 1-4 under the game's Properties in Dolphin (see Troubleshooting)")
    usable, blocked = _usb_wii_remotes()
    if blocked:
        config.log.warning("Wii Remote sensor on USB: Dolphin can open %d slot(s), not %d", usable, blocked)
        return ("using real Wii Remotes, but Dolphin isn't allowed to open the Wii Remote sensor on USB "
                "(see Troubleshooting)")
    if usable:
        return "using real Wii Remotes on the USB sensor (press 1+2 on each to connect)"
    return "using real Wii Remotes (press 1+2 on each to connect; a DolphinBar has to be in mode 4)"


# While a Wii game runs (bin/romm_launch.py runs this in the background): did the Dolphin that actually
# started get the setting, and who has the Wii Remote sensor open? Settings given on the command line only
# work if they reach Dolphin itself, so this looks at Dolphin's own command line rather than trusting ours.
DOLPHIN_PROGRAMS = ("dolphin-emu", "dolphin-emu-nogui")
CHECK_FIND_FOR = 45.0  # seconds to wait for Dolphin to appear (EmuDeck's launcher updates itself first)
CHECK_SETTLE = 20.0    # then seconds to let Dolphin look for remotes before seeing who has the sensor open
# Dolphin's own messages about real Wii Remotes (see _dolphin_real_wiimotes_args), as it writes them, and what
# each means for the player; the first that applies is reported.
DOLPHIN_SAYS = [
    ("has the Linux 'wiimote' driver attached",
     "The remote is paired with the system's Bluetooth, which keeps it from Dolphin: forget it in Bluetooth settings"),
    ("Do you have permission to access the device",
     "Dolphin isn't allowed to open the Wii Remote sensor"),
    ("Failed to connect real wiimote", "Dolphin found a remote but couldn't connect to it"),
    ("Found ", "Dolphin found a Wii Remote"),
]


def _dolphin_says(log_file, start):
    """Dolphin's Wii Remote messages in the game's log since it started (Dolphin writes "...[Wiimote]: text")."""
    try:
        with open(log_file, "rb") as log:
            log.seek(start)
            text = log.read().decode(errors="replace")
    except OSError:
        return []
    return [line.split("[Wiimote]:", 1)[1].strip() for line in text.splitlines() if "[Wiimote]:" in line]


def _explain(messages):
    """What Dolphin's messages mean, in a few words (the first that applies), or what their absence means."""
    for marker, meaning in DOLPHIN_SAYS:
        if any(marker in message for message in messages):
            return meaning
    return "Dolphin hasn't seen a Wii Remote yet"


def _find_dolphin(root_pid):
    """Dolphin's process among those the game's command started: (pid, its command line), or (None, [])
    if it didn't appear in time or the game closed first."""
    deadline = time.monotonic() + CHECK_FIND_FOR
    while time.monotonic() < deadline:
        for pid in procs.descendants(root_pid):
            args = procs.command_line(pid)
            if args and Path(args[0]).name in DOLPHIN_PROGRAMS:
                return pid, args
        if procs.start_time(root_pid) is None:
            return None, []
        time.sleep(1)
    return None, []


def _dolphin_check(root_pid, log_file=None, log_start=0):
    """(True, what's going on) once Dolphin is running with real Wii Remotes, (False, why not) if it isn't,
    or None if Dolphin couldn't be found to look at. Everything it sees goes into the log too. With the game's
    log (and where this game's part of it starts), Dolphin's own Wii Remote messages are added."""
    result = _dolphin_findings(root_pid)
    if result is None or log_file is None:
        return result
    ok, text = result
    if not ok:
        return result  # Dolphin wasn't told to use real remotes, so it has nothing to say about them
    messages = _dolphin_says(log_file, log_start)
    config.log.info("Wii Remote check: Dolphin said %s", messages or "nothing about Wii Remotes")
    return ok, f"{text}. {_explain(messages)}"


def _dolphin_findings(root_pid):
    """What the processes show: Dolphin's command line, and who has the Wii Remote sensor open."""
    pid, args = _find_dolphin(root_pid)
    if pid is None:
        config.log.warning("Wii Remote check: no Dolphin found under process %s", root_pid)
        return None
    config.log.info("Wii Remote check: Dolphin is process %s, started as %s", pid, args)
    for line in _wii_surroundings(pid):
        config.log.info("Wii Remote check: %s", line)
    wanted = [a for a in _dolphin_real_wiimotes_args() if a != "-C"]
    if any(setting not in args for setting in wanted):
        return False, "Dolphin was started without the real Wii Remote setting, so it uses emulated remotes"
    time.sleep(CHECK_SETTLE)
    slots = _usb_wii_remote_slots()
    dolphin = {pid, *procs.descendants(pid)}  # Dolphin, and anything it started itself
    others, dolphin_has_it = set(), False
    for device, _ in slots:
        holders = procs.holding_open(device)
        config.log.info("Wii Remote check: %s is open in %s", device, holders or "nothing")
        for holder, holder_name in holders.items():
            if holder in dolphin:
                dolphin_has_it = True
            else:
                others.add(holder_name or f"process {holder}")
    if others:
        verb = "have" if len(others) > 1 else "has"
        return True, (f"Dolphin is using real Wii Remotes, but {' and '.join(sorted(others))} also "
                      f"{verb} the Wii Remote sensor open, which can stop remotes connecting")
    if dolphin_has_it:
        return True, "Dolphin is using real Wii Remotes and has the USB sensor open"
    if any(not openable for _, openable in slots):
        return True, ("Dolphin is using real Wii Remotes, but the Wii Remote sensor's device file can't be "
                      "opened (it's missing or not allowed), so remotes on it can't connect")
    if slots:
        return True, ("Dolphin is using real Wii Remotes; it hasn't opened the USB sensor yet "
                      "(press 1+2 on a remote, or the sensor's sync button)")
    return True, "Dolphin is using real Wii Remotes (press 1+2 on each; a DolphinBar has to be in mode 4)"


# What's around Dolphin, for launch.log only: what differs between a launch from Game Mode (where real
# remotes don't connect on some setups) and Desktop Mode (where they do). Only these variables are written
# out, and only the names of the ones that hold addresses or keys; the log never gets anything secret.
DOLPHIN_ENV_SHOWN = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION",
                     "QT_QPA_PLATFORM", "SDL_VIDEODRIVER", "FLATPAK_ID", "container", "SteamDeck",
                     "SteamGamepadUI", "SteamAppId", "SteamGameId", "ENABLE_GAMESCOPE_WSI", "STEAM_MULTIPLE_XWAYLANDS")
DOLPHIN_ENV_PRESENT = ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "LD_PRELOAD",
                       "GAMESCOPE_WAYLAND_DISPLAY", "SDL_GAMECONTROLLERCONFIG")
NINTENDO_HID = "0000057E"  # Nintendo's vendor id in HID_ID
BLUETOOTH_BUS = "0005"
DOLPHIN_FLATPAK = "org.DolphinEmu.dolphin-emu"
FLATPAK_METADATA = [Path("/var/lib/flatpak/app") / DOLPHIN_FLATPAK / "current/active/metadata",
                    H / ".local/share/flatpak/app" / DOLPHIN_FLATPAK / "current/active/metadata"]
FLATPAK_OVERRIDES = [Path("/var/lib/flatpak/overrides") / DOLPHIN_FLATPAK,
                     H / ".local/share/flatpak/overrides" / DOLPHIN_FLATPAK]
RFKILL = Path("/sys/class/rfkill")


def _wii_surroundings(dolphin_pid):
    """Lines for launch.log describing what Dolphin runs in: the session (Game Mode or desktop), Dolphin's
    environment, the flatpak's device access, the Bluetooth radio, and every Nintendo HID device with its
    driver and who has it open. Read-only; nothing here changes anything."""
    lines = []
    env = procs.environment(dolphin_pid)
    if env:
        shown = {k: env[k] for k in DOLPHIN_ENV_SHOWN if k in env}
        present = [k for k in DOLPHIN_ENV_PRESENT if env.get(k)]
        lines.append(f"Dolphin's environment: {shown}; also set: {present or 'none of ' + str(list(DOLPHIN_ENV_PRESENT))}")
    else:
        lines.append("Dolphin's environment couldn't be read")
    gamescope = [pid for pid in _pids() if procs.name(pid).startswith("gamescope")]
    lines.append(f"session: {'Game Mode (gamescope is running)' if gamescope else 'desktop (no gamescope process)'}")
    for path in FLATPAK_METADATA + FLATPAK_OVERRIDES:
        devices = ini.get_value(path, "Context", "devices") if path.is_file() else None
        if devices is not None:
            lines.append(f"flatpak devices in {path}: {devices}")
    radios = []
    try:
        for radio in sorted(RFKILL.iterdir()):
            if _read(radio / "type") == "bluetooth":
                radios.append(f"{_read(radio / 'name')} soft-blocked={_read(radio / 'soft')} hard-blocked={_read(radio / 'hard')}")
    except OSError:
        pass
    lines.append(f"Bluetooth radios: {radios or 'none found'}")
    try:
        entries = sorted(HIDRAW.iterdir())
    except OSError:
        entries = []
    found = 0
    for entry in entries:
        uevent = dict(line.partition("=")[::2] for line in _read(entry / "device" / "uevent").splitlines())
        bus, _, ids = uevent.get("HID_ID", "").upper().partition(":")
        if not ids.startswith(NINTENDO_HID):
            continue
        found += 1
        device = DEV / entry.name
        try:
            driver = os.path.basename(os.readlink(entry / "device" / "driver"))
        except OSError:
            driver = "none"
        how = {USB_BUS: "USB", BLUETOOTH_BUS: "Bluetooth"}.get(bus, f"bus {bus}")
        openable = os.access(device, os.R_OK | os.W_OK)
        lines.append(f"{device}: {uevent.get('HID_NAME', '?')} ({ids}) on {how}, kernel driver {driver}, "
                     f"{'can' if openable else 'can not'} be opened, open in {procs.holding_open(device) or 'nothing'}")
    if not found:
        lines.append("no Nintendo HID devices (no Wii Remote or DolphinBar seen by the system right now)")
    return lines


def _pids():
    """Every process id on the system right now."""
    try:
        return [int(e.name) for e in Path("/proc").iterdir() if e.name.isdigit()]
    except OSError:
        return []


def check_running(game, emulator_pid, log_file=None, log_start=0):
    """While the game runs: let the turned-on preset check it really took effect, then say so in a popup
    and on the game page. Does nothing for presets without a check. log_file is the game's launch log, which
    holds the emulator's own messages from log_start on."""
    platform = game.get("system")
    if not enabled(platform):
        return
    preset = _turned_on_preset(platform)
    if not preset or "check" not in preset:
        return
    result = preset["check"](emulator_pid, log_file, log_start)
    if result is None:
        return
    ok, text = result
    config.notify(preset["label"] if ok else f"{preset['label']}: not working", text)
    _report(platform, ok, text)


# The presets on offer. DEVICES: only on that handheld (recognised by its firmware's name);
# ANY_DEVICE: everywhere. Each preset: a label and description for the game page, whether it needs
# the motion server, and how it changes the emulator for one game: plan() lists settings to change in its
# files (put back after the game), args() lists arguments for the emulator's command line (gone when it
# closes). Optionally running() says what's going on during the game (by default, that it's reading the
# Ally's motion), and check(emulator_pid) looks at the running emulator to confirm the preset took effect.
ALLY_MOTION = "Motion and tilt from the Ally's own sensor"
DEVICES = {
    "rog-ally": {
        "matches": lambda name: "ally" in name.lower() and ("rog" in name.lower() or "asus" in name.lower()),
        "presets": {
            "switch": {"label": "Ally motion (gyro & tilt) for Switch", "motion": True, "plan": _ryujinx_motion,
                       "about": f"{ALLY_MOTION}. Your own Ryujinx motion settings come back when the game closes."},
            "wiiu": {"label": "Ally motion (gyro) for Wii U", "motion": True, "plan": _cemu_motion,
                     "about": f"{ALLY_MOTION}, as the GamePad's motion in Cemu. Your own Cemu controller "
                              "settings come back when the game closes."},
            "3ds": {"label": "Ally motion (gyro) for 3DS", "motion": True, "plan": _azahar_motion,
                    "about": f"{ALLY_MOTION}, as the 3DS's motion in Azahar. Your own Azahar settings come back "
                             "when the game closes."},
        },
    },
}
ANY_DEVICE = {
    "wii": {"label": "Use my real Wii Remotes", "motion": False, "args": _dolphin_real_wiimotes_args,
            "about": "Dolphin uses real Wii Remotes for all four players instead of emulated ones; press 1+2 on "
                     "a remote to connect it. A DolphinBar has to be in mode 4. Only this game is told to use "
                     "them: your Dolphin settings aren't changed.",
            "running": _wii_remotes_running, "check": _dolphin_check},
}


# ---------- what's available ----------

def device():
    """(device key, its name) for the handheld this is running on, or (None, name)."""
    name = " ".join(_read(DMI / f) for f in ("sys_vendor", "product_name", "board_name")).strip()
    for key, d in DEVICES.items():
        if d["matches"](name):
            return key, name
    return None, name


def preset_for(platform):
    """The preset for a platform (the plugin's system key, e.g. "switch") on this device, or None."""
    key, _ = device()
    return (DEVICES[key]["presets"].get(platform) if key else None) or ANY_DEVICE.get(platform)


def enabled(platform):
    """Turned on for this platform."""
    return bool(config.load("settings").get("controller_presets", {}).get(platform))


def set_enabled(platform, on):
    """Turn a platform's preset on or off. Off puts the emulator's settings back right away."""
    if on and not preset_for(platform):
        raise ValueError("There's no preset for this platform on this device")
    s = config.load("settings")
    s.setdefault("controller_presets", {})[platform] = bool(on)
    config.save("settings", s)
    if not on:
        restore()


def status(platform):
    """For the game page: is motion calibrated, and how did the last game go."""
    return {"calibrated": motion.calibrated(), "last": config.load(STATUS).get(platform, "")}


# ---------- around a game (bin/romm_launch.py) ----------

def apply(game, launcher_pid=None):
    """Before a game starts: undo anything left from last time, then apply its platform's preset.
    Returns None (preset off), or (ok, what to tell the user)."""
    restore()
    platform = game.get("system")
    if not enabled(platform):
        return None
    preset = _turned_on_preset(platform)
    if not preset:
        return None
    backup = {}
    if preset["motion"]:
        if not motion.calibrated():
            return _report(platform, False, "Not calibrated yet: press Calibrate motion on the game's page")
        if _systemctl("is-active", DECK_MOTION_SERVICE).strip() == "active":  # it would hold the motion port
            _systemctl("stop", DECK_MOTION_SERVICE)
            backup["_restart_deck_motion_service"] = True
        config.save(BACKUP, backup)
        ok, why = _start_server(launcher_pid or os.getpid(), backup)
        if not ok:
            restore()
            return _report(platform, False, why)
    changes = preset["plan"]() if "plan" in preset else []
    backup["_changes"] = changes
    config.save(BACKUP, backup)  # recorded before anything changes, so a crash midway is undone too
    for c in changes:
        _set(c, c["ours"])
    config.log.info("Controller preset on for %s (%s): %d settings changed", game["name"], platform, len(changes))
    running = preset["running"]() if "running" in preset else "reading the Ally's motion"
    return _report(platform, True, f"{preset['label']} · {running}")


def launch_args(game):
    """Arguments the game's turned-on preset adds to the emulator's command (none for most presets).
    Called after apply() has turned the preset on for this launch."""
    platform = game.get("system")
    if not enabled(platform):
        return []
    preset = _turned_on_preset(platform)
    return preset["args"]() if preset and "args" in preset else []


def _turned_on_preset(platform):
    """The preset to apply for a platform that's turned on. A device preset could only have been
    turned on on that device, so it's looked up without detecting the device again (that reads
    firmware files, and the launcher calls this before every game)."""
    preset = preset_for(platform)
    if preset:
        return preset
    for d in DEVICES.values():
        if platform in d["presets"]:
            return d["presets"][platform]
    return None


def applied():
    """Is a preset applied right now (between apply and restore)?"""
    return bool(config.load(BACKUP))


def restore():
    """Put back the settings a preset changed, and stop its motion server
    (after the game, after a crash, or when the preset is turned off)."""
    backup = config.load(BACKUP)
    if not backup:
        return
    for c in reversed(backup.get("_changes") or []):
        try:
            if _get(c) == c["ours"]:  # only if it's still the preset's: a change made meanwhile is kept
                _set(c, c["before"])
        except (OSError, ValueError):
            config.log.exception("Couldn't put back %s in %s", c.get("key"), c.get("path"))
    if backup.get("_motion_server"):
        procs.stop(*backup["_motion_server"])
    if backup.get("_restart_deck_motion_service"):
        _systemctl("start", DECK_MOTION_SERVICE)
    config.save(BACKUP, {})
    config.log.info("Controller settings restored")


# ---------- reading and changing one setting ----------
#
# Every setting a preset touches is described by a "change" record, saved in controller-backup.json
# before anything is written:
#   kind    how to read and write it: "ryujinx" (a player's motion block in Ryujinx's Config.json),
#           "ini" (one key in an INI file), "cemu" (a <controller> block in a Cemu profile)
#   path    the file
#   key     which setting: the player's index (ryujinx), [section, key] (ini), unused (cemu)
#   before  its value before the preset (None: it wasn't there)
#   ours    the value the preset sets
# Being plain JSON, the records survive a crash, and restore() can undo them in a later process.

def _change(kind, path, key, before, ours):
    """A change record (see above)."""
    return {"kind": kind, "path": str(path), "key": key, "before": before, "ours": ours}


def _get(c):
    """The setting's current value in the file (None if it isn't there)."""
    path = Path(c["path"])
    if c["kind"] == "ryujinx":
        entries = (_load_json(path) or {}).get("input_config") or []
        return entries[c["key"]].get("motion") if c["key"] < len(entries) else None
    if c["kind"] == "ini":
        return ini.get_value(path, *c["key"])
    if c["kind"] == "cemu":  # our block is either in the profile, exactly as we wrote it, or not
        if path.is_file() and c["ours"] in path.read_text():
            return c["ours"]
        return None
    raise ValueError(c["kind"])


def _set(c, value):
    """Write `value` into the setting (None: remove it), touching nothing else in the file."""
    path = Path(c["path"])
    if c["kind"] == "ryujinx":
        cfg = _load_json(path)
        entries = (cfg or {}).get("input_config") or []
        if c["key"] < len(entries):
            if value is None:
                entries[c["key"]].pop("motion", None)
            else:
                entries[c["key"]]["motion"] = value
            _save_json(path, cfg)
    elif c["kind"] == "ini":
        ini.set_value(path, *c["key"], value)
    elif c["kind"] == "cemu":
        text = path.read_text()
        if value is None:
            text = text.replace(c["ours"], "", 1)
        elif c["ours"] not in text:
            text = _insert_first_controller(text, value)
        config.write_atomic(path, text)


def _insert_first_controller(profile, block):
    """A Cemu profile with `block` added as its first <controller>: Cemu takes motion from the
    first controller that has it, so ours has to come before the player's own ones."""
    first = re.search(r"^\s*<controller>", profile, re.M)
    if not first:  # a profile with no controllers yet: before the closing tag
        first = re.search(r"^\s*</emulated_controller>", profile, re.M)
    if not first:
        return profile  # not a profile we understand: leave it alone
    return profile[:first.start()] + block + profile[first.start():]


def _cemu_has_dsu(path):
    """Does this Cemu profile already read motion from 127.0.0.1:26760?"""
    try:
        text = Path(path).read_text()
    except OSError:
        return False
    # (Regular expressions rather than an XML parser: Decky's bundled Python may lack xml.etree.)
    for block in re.findall(r"<controller>(.*?)</controller>", text, re.S):
        is_dsu = _xml_tag(block, "api") == "DSUController" and _xml_tag(block, "motion") == "true"
        # Cemu's DSU controller uses 127.0.0.1:26760 when the profile doesn't say otherwise
        right_address = (_xml_tag(block, "ip", motion.HOST) == motion.HOST
                         and _xml_tag(block, "port", str(motion.PORT)) == str(motion.PORT))
        if is_dsu and right_address:
            return True
    return False


def _xml_tag(block, name, default=""):
    """The text of the first <name>...</name> in `block`, or `default` if there's none."""
    m = re.search(rf"<{name}>\s*(.*?)\s*</{name}>", block, re.S)
    return m[1] if m else default


# ---------- the motion server process ----------

def _start_server(launcher_pid, backup):
    """Start bin/romm_motion.py and wait until it's serving. Returns (ok, reason if not).

    It runs as its own process (not a thread of the launcher) so that it outlives nothing: it watches
    the launcher and stops when the game is over, however the game ended. It reports through
    settings/motion-ready.json because it has no other channel back to the launcher.
    """
    ready = config.SETTINGS_DIR / "motion-ready.json"
    ready.unlink(missing_ok=True)
    command = [sys.executable or config.PYTHON, str(MOTION_SERVER), str(launcher_pid), str(procs.start_time(launcher_pid))]
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            preexec_fn=procs.default_close_signals)
    backup["_motion_server"] = [proc.pid, procs.start_time(proc.pid)]
    config.save(BACKUP, backup)  # so restore() stops it even if the rest goes wrong
    for _ in range(50):  # up to 5 s
        if ready.exists():
            answer = config.load("motion-ready")
            if answer.get("ok"):
                return True, ""
            return False, answer.get("error") or "Motion server failed"
        if proc.poll() is not None:  # it exited without saying why
            break
        time.sleep(0.1)
    return False, "Motion server didn't start"


# ---------- helpers ----------

def _read(path):
    """A small text file's contents, or "" if it can't be read (firmware info files may be missing)."""
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _load_json(path):
    """An emulator's JSON settings, or None if missing or unreadable (then the preset leaves it alone)."""
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def _save_json(path, cfg):
    """Write an emulator's JSON settings back (in one step, see config.write_atomic)."""
    config.write_atomic(path, json.dumps(cfg, indent=2))


def _report(platform, ok, text):
    """Remember how applying the preset went (the game page shows it), and pass the result on."""
    st = config.load(STATUS)
    st[platform] = ("Last game: " if ok else "Last game: not applied. ") + text.split(" · ")[-1]
    config.save(STATUS, st)
    return ok, text


def _systemctl(*args):
    """Run `systemctl --user ...` and return what it printed ("" if it couldn't run)."""
    try:
        r = subprocess.run(["systemctl", "--user", *args], env=_user_env(), capture_output=True, text=True, timeout=30)
        return r.stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        config.log.warning("systemctl --user %s didn't run: %s", " ".join(args), e)
        return ""


def _user_env():
    """systemctl --user needs the session's bus, which Decky's own process may not have."""
    run = f"/run/user/{os.getuid()}"
    return {**os.environ, "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", run),
            "DBUS_SESSION_BUS_ADDRESS": os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={run}/bus")}
