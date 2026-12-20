"""Controller presets: motion on the ROG Ally (Switch, Wii U, 3DS) and real Wii Remotes in Dolphin."""
from backend.harness import *
from romm_deck import presets as PR, motion as MO, ini as INI


async def run():
    # ======== device controller preset (Switch on a ROG Ally) ========
    DMI.mkdir()
    (DMI / "sys_vendor").write_text("ASUSTeK COMPUTER INC.\n"); (DMI / "product_name").write_text("ROG Xbox Ally X RC73XA\n")
    PR.DMI = DMI
    mine = {"motion_backend": "GamepadDriver", "sensitivity": 100, "gyro_deadzone": 1, "enable_motion": True}
    p2 = {"player_index": "Player2", "motion": {"motion_backend": "GamepadDriver"}, "id": "p2"}
    ryu_cfg = HOME / ".config/Ryujinx/Config.json"; ryu_cfg.parent.mkdir(parents=True, exist_ok=True)
    original = {"game_dirs": ["x"], "input_config": [{"player_index": "Player1", "motion": dict(mine), "id": "ally"}, p2,
                                                      {"player_index": "Handheld", "motion": dict(mine), "id": "ally"}]}
    ryu_cfg.write_text(json.dumps(original))
    g = await P.game(70)
    check(g["preset"] and g["preset"]["label"] == "Ally motion (gyro & tilt) for Switch" and g["preset"]["on"] is False
          and g["preset"]["calibrated"] is False, f"the Ally preset shows on a Switch game page, off, not calibrated: {g['preset']}")
    check((await P.game(3))["preset"] is None, "no preset on platforms that don't have one (GameCube)")
    launch(70)
    check(json.loads(ryu_cfg.read_text()) == original, "preset off: Ryujinx settings untouched")

    r = await P.set_preset("switch", True)
    check(r["ok"] and (await P.game(70))["preset"]["on"], "turning it on: nothing to download or install")

    # not calibrated yet: the game starts normally, settings untouched, and you're told why
    await popups()
    launch(70)
    got = await popups()
    check(json.loads(ryu_cfg.read_text()) == original and ("Controller preset not applied", "Not calibrated yet: press Calibrate motion on the game's page") in got,
          f"not calibrated: nothing changed, and a popup says what to do: {[x for x in got if 'ontroller' in x[0]]}")

    # calibration from the game page: steps go to the panel, the result is kept
    real_cal = MO.calibrate
    def fake_cal(progress, **kw):
        progress("Lay it flat on a table, screen up, and let go"); progress("Calibrated")
        config.save(MO.CALIBRATION, {"sensor": "bmi323-imu", "rows": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]})
    MO.calibrate = fake_cal
    events[:] = []
    r = await P.calibrate_motion(); await asyncio.sleep(0.05)
    steps = [e[1] for e in events if e[0] == "calibration"]
    check(r["ok"] and steps[0].startswith("Lay it flat") and (await P.game(70))["preset"]["calibrated"], f"calibrate: steps shown, then calibrated ({steps})")
    def bad_cal(progress, **kw): raise MO.SensorError("Didn't see it being stood up. Try again")
    MO.calibrate = bad_cal
    r = await P.calibrate_motion()
    check(not r["ok"] and "stood up" in r["error"] and MO.calibrated(), "a failed calibration says why and keeps the previous one")
    MO.calibrate = real_cal

    # playing: Ryujinx reads motion from the plugin's own server, which reads the sensor
    launch(70)
    motion_seen = (FAKE / "motion-during-game.txt").read_text().split()
    check(len(motion_seen) == 6 and [round(float(v), 2) for v in motion_seen[:3]] == [0.0, -1.0, 0.0],
          f"during the game Ryujinx gets the sensor's motion from the motion server (lying flat: 1 g down): {motion_seen}")
    during = json.loads((FAKE / "config-during-game.json").read_text())["input_config"]
    check(during[0]["motion"] == PR.DSU_MOTION and during[2]["motion"] == PR.DSU_MOTION and during[1] == p2,
          "while playing: player 1 and handheld read motion from the plugin; player 2 untouched")
    check(json.loads(ryu_cfg.read_text()) == original and config.load("controller-backup") == {}, "after the game: your settings are back exactly")
    time.sleep(0.3)
    def our_motion_servers():  # this run's only: another test run on the machine may have its own going
        mine = str(PLUG / "bin/romm_motion.py").encode()
        found = []
        for p in Path("/proc").iterdir():
            try:
                if p.name.isdigit() and mine in (p / "cmdline").read_bytes():
                    found.append(p.name)
            except OSError:  # it ended while we looked
                pass
        return found
    check(not our_motion_servers(), "the motion server is gone after the game")
    st = (await P.game(70))["preset"]
    check(st["last"] == "Last game: reading the Ally's motion", f"the game page shows how the last game went: {st['last']}")

    # a crash mid-game leaves the preset applied: the next launch of anything puts it back first
    PR.apply(config.load("installed")["70"])
    check(json.loads(ryu_cfg.read_text())["input_config"][0]["motion"] == PR.DSU_MOTION, "(simulated crash: preset still applied)")
    await P.set_preset("switch", False)
    check(json.loads(ryu_cfg.read_text()) == original and config.load("controller-backup") == {}, "turning it off puts your settings back right away")
    launch(70)
    check(json.loads(ryu_cfg.read_text()) == original, "and the next launch leaves them alone")
    # a change you make in Ryujinx during the game is kept
    await P.set_preset("switch", True)
    PR.apply(config.load("installed")["70"])
    cfg = json.loads(ryu_cfg.read_text()); cfg["input_config"][0]["motion"]["sensitivity"] = 150; ryu_cfg.write_text(json.dumps(cfg))
    PR.restore()
    after = json.loads(ryu_cfg.read_text())["input_config"]
    check(after[0]["motion"]["sensitivity"] == 150 and after[2]["motion"] == mine, "a motion change you made in Ryujinx meanwhile is kept")
    ryu_cfg.write_text(json.dumps(original))

    # EmuDeck's own motion server running (not ours): paused for the game (it would hold the port), then back
    (FAKE / "server-active").write_text("")
    launch(70)
    check((FAKE / "server-during-game").read_text().strip() == "no" and (FAKE / "server-active").exists()
          and len((FAKE / "motion-during-game.txt").read_text().split()) == 6,
          "a motion server you had running is paused during the game and started again after")
    (FAKE / "server-active").unlink()
    # something else holding the port: the game still starts, settings untouched, you're told
    blocker = __import__("socket").socket(2, 2); blocker.bind(("127.0.0.1", DSU))
    await popups(); launch(70)
    got = await popups(); blocker.close()
    check(json.loads(ryu_cfg.read_text()) == original and any(t == "Controller preset not applied" and "port" in b for t, b in got),
          f"port taken by something else: not applied, and you're told: {[x for x in got if 'ontroller' in x[0]]}")
    # the sensor can't be read (e.g. a future InputPlumber streams from it): same, with the reason
    (IIO_DEV / "in_accel_x_raw").write_text("busy\n")
    await popups(); launch(70)
    got = await popups(); (IIO_DEV / "in_accel_x_raw").write_text("0\n")
    check(json.loads(ryu_cfg.read_text()) == original and any(t == "Controller preset not applied" and "motion sensor" in b for t, b in got),
          f"sensor unreadable: not applied, and you're told: {[x for x in got if 'ontroller' in x[0]]}")
    # ======== Wii U (Cemu) and 3DS (Azahar): the same motion, EmuDeck's configs ========
    def dsu_reading():
        r = subprocess.run([sys.executable, str(TESTS / "dsu_client.py")], capture_output=True, text=True)
        return r.stdout.split()
    cemu = HOME / ".config/Cemu/controllerProfiles/controller0.xml"; cemu.parent.mkdir(parents=True)
    emudeck_cemu = fixture("cemu-controller0.xml"); cemu.write_bytes(emudeck_cemu)
    wiiu = {"system": "wiiu", "name": "Splatoon"}
    check(P._preset_info("wiiu")["label"] == "Ally motion (gyro) for Wii U" and P._preset_info("wiiu")["motion"], "Wii U preset offered on the Ally")
    await P.set_preset("wiiu", True)
    ok, text = PR.apply(wiiu, os.getpid())
    reading = dsu_reading()
    check(ok and cemu.read_bytes() == emudeck_cemu and len(reading) == 6, f"Wii U, EmuDeck's Cemu profile already reads our motion server: unchanged, motion served ({text}, {reading})")
    PR.restore()
    check(cemu.read_bytes() == emudeck_cemu and dsu_reading()[0] == "no-motion", "…and after the game: still unchanged, motion server stopped")
    own = emudeck_cemu.replace(b"<api>DSUController</api>", b"<api>SDLController</api>", 1)  # someone's own profile, no motion
    cemu.write_bytes(own)
    PR.apply(wiiu, os.getpid())
    during = cemu.read_text()
    check(PR._cemu_has_dsu(cemu) and "RomM Deck motion" in during and __import__("xml.etree.ElementTree").etree.ElementTree.fromstring(during) is not None,
          "a Cemu profile without motion gets a motion source for the game (still valid XML)")
    PR.restore()
    check(cemu.read_bytes() == own, "…removed after, the file exactly as it was")
    await P.set_preset("wiiu", False)

    azahar = HOME / ".config/azahar-emu/qt-config.ini"; azahar.parent.mkdir(parents=True)
    emudeck_azahar = fixture("azahar-qt-config.ini"); azahar.write_bytes(emudeck_azahar)
    n3ds = {"system": "3ds", "name": "Ocarina 3D"}
    await P.set_preset("3ds", True)
    ok, text = PR.apply(n3ds, os.getpid())
    check(ok and azahar.read_bytes() == emudeck_azahar and len(dsu_reading()) == 6, f"3DS, EmuDeck's Azahar config already reads our motion server: unchanged, motion served ({text})")
    PR.restore()
    mouse = emudeck_azahar.replace(b"profiles\\1\\motion_device=engine:cemuhookudp", b"profiles\\1\\motion_device=engine:motion_emu,update_period:100")
    mouse = mouse.replace(b"profiles\\1\\motion_device\\default=false", b"profiles\\1\\motion_device\\default=true")
    check(mouse != emudeck_azahar, "(test setup: Azahar profile 1 set to mouse motion)")
    azahar.write_bytes(mouse)
    PR.apply(n3ds, os.getpid())
    lines = azahar.read_text().splitlines()
    check("profiles\\1\\motion_device=engine:cemuhookudp" in lines and "profiles\\1\\motion_device\\default=false" in lines
          and "profiles\\2\\motion_device=engine:cemuhookudp" in lines, "an Azahar profile using mouse motion reads the Ally's motion during the game (Qt's 'default' flag cleared too)")
    PR.restore()
    check(azahar.read_bytes() == mouse, "…and goes back exactly after")
    await P.set_preset("3ds", False)

    # ======== Wii (Dolphin): real Wii Remotes, on any device ========
    dol = HOME / ".var/app/org.DolphinEmu.dolphin-emu/config/dolphin-emu"; dol.mkdir(parents=True)
    wm, core = dol / "WiimoteNew.ini", dol / "Dolphin.ini"
    emudeck_wm, emudeck_core = (TESTS / "fixtures/dolphin-WiimoteNew.ini").read_bytes(), (TESTS / "fixtures/dolphin-Dolphin.ini").read_bytes()
    wm.write_bytes(emudeck_wm); core.write_bytes(emudeck_core)
    wii = {"system": "wii", "name": "Mario Kart Wii"}
    info = P._preset_info("wii")
    check(info and info["label"] == "Use my real Wii Remotes" and info["motion"] is False, f"Wii preset offered: {info and info['label']}")
    await P.set_preset("wii", True)
    calibration = config.load(MO.CALIBRATION); config.save(MO.CALIBRATION, {})  # (doesn't need motion calibrated)
    # raw HID devices: a fake /sys/class/hidraw and /dev, with a gamepad on USB and a Wii Remote on Bluetooth
    hidraw, dev = FAKE / "hidraw", FAKE / "dev"; dev.mkdir()
    PR.HIDRAW, PR.DEV = hidraw, dev
    def hid_device(name, hid_id, openable=True):
        (hidraw / name / "device").mkdir(parents=True)
        (hidraw / name / "device/uevent").write_text(f"DRIVER=hid-generic\nHID_ID={hid_id}\nHID_NAME=test\n")
        if openable:
            (dev / name).write_text("")
    hid_device("hidraw0", "0003:0000045E:0000028E")  # a USB gamepad
    hid_device("hidraw1", "0005:0000057E:00000306")  # a Wii Remote paired over Bluetooth: Dolphin finds those itself
    real = ["-C", "Wiimote.Wiimote1.Source=2", "-C", "Wiimote.Wiimote2.Source=2", "-C", "Wiimote.Wiimote3.Source=2",
            "-C", "Wiimote.Wiimote4.Source=2", "-C", "Dolphin.Core.WiimoteContinuousScanning=True",
            "-C", "Dolphin.BluetoothPassthrough.Enabled=False", "-C", "Logger.Logs.Wiimote=True", "-C", "Logger.Options.WriteToConsole=True", "-C", "Logger.Options.Verbosity=3"]
    ok, text = PR.apply(wii, os.getpid())
    check(ok and PR.launch_args(wii) == real and dsu_reading()[0] == "no-motion",
          f"during a Wii game: Dolphin is told on its command line to use four real Wii Remotes and keep looking for them, no motion server ({text})")
    check(wm.read_bytes() == emudeck_wm and core.read_bytes() == emudeck_core,
          "…and Dolphin's settings files aren't touched")
    # EmuDeck's launcher (its controller AutoMap) sets every remote back to emulated in WiimoteNew.ini right
    # before Dolphin starts, which is what undid this preset when it changed that file. -C ranks above the file.
    INI.set_value(wm, "Wiimote1", "Source", "1")
    check(PR.launch_args(wii) == real, "EmuDeck setting the remotes to emulated in WiimoteNew.ini doesn't change what Dolphin is told")
    wm.write_bytes(emudeck_wm)
    check("DolphinBar has to be in mode 4" in text and "mode 4" in config.load(PR.STATUS)["wii"],
          f"no Wii Remote sensor on USB: the popup and the game page say a DolphinBar needs mode 4 ({text})")
    PR.restore()
    hid_device("hidraw2", "0003:0000057e:00000306")  # a DolphinBar in mode 4 (ids in either case)
    hid_device("hidraw3", "0003:0000057E:00000330")
    ok, text = PR.apply(wii, os.getpid())
    check(ok and "on the USB sensor" in text, f"a DolphinBar in mode 4 that Dolphin can open: said so ({text})")
    PR.restore()
    hid_device("hidraw4", "0003:0000057E:00000306", openable=False)  # a slot Dolphin isn't allowed to open
    ok, text = PR.apply(wii, os.getpid())
    check(ok and "isn't allowed to open the Wii Remote sensor" in text and PR.launch_args(wii) == real,
          f"a sensor Dolphin can't open: the preset still applies, and says why remotes on it won't connect ({text})")
    # a game's own Dolphin settings that pick emulated remotes rank above the command line: said so
    gs = HOME / ".var/app/org.DolphinEmu.dolphin-emu/data/dolphin-emu/GameSettings"; gs.mkdir(parents=True, exist_ok=True)
    (gs / "RMCE01.ini").write_text("[Controls]\nWiimoteSource0 = 1\n")
    (gs / "SMNE01.ini").write_text("[Controls]\nWiimoteSource0 = 2\n[Core]\nCPUThread = False\n")
    ok, text = PR.apply(wii, os.getpid())
    check(ok and "RMCE01.ini" in text and "SMNE01.ini" not in text and PR.launch_args(wii) == real,
          f"a game's Dolphin settings choosing emulated remotes: named in the popup ({text})")
    PR.restore(); shutil.rmtree(gs)
    shutil.rmtree(hidraw); PR.HIDRAW = hidraw  # no raw HID devices at all
    ok, text = PR.apply(wii, os.getpid())
    check(ok and "mode 4" in text, f"no raw HID devices at all: no error ({text})")
    PR.restore()
    check(wm.read_bytes() == emudeck_wm and core.read_bytes() == emudeck_core and config.load("controller-backup") == {},
          "after the game: nothing to put back, both Dolphin files exactly as they were")

    # the arguments reach Dolphin through EmuDeck's launcher, before the game's own
    wii_game = {"system": "wii", "name": "Mario Kart Wii", "launch": str(HOME / "Emulation/roms/wii/Mario Kart Wii.rvz")}
    cmd, env, cwd = library.launch_command(wii_game, real)
    check(cmd == ["bash", str(L / "dolphin-emu.sh"), *real, "-b", "-e", wii_game["launch"]], f"RomM Deck card: {cmd}")
    (FAKE / "calls.log").write_text("")
    subprocess.run(cmd, env=env)
    check((FAKE / "calls.log").read_text().strip() == f"dolphin 0 {' '.join(real)} -b -e {wii_game['launch']}",
          f"…and EmuDeck's launcher passes them on: {(FAKE / 'calls.log').read_text()!r}")
    taken = {**wii_game, "original": {"exe": f'"{L}/dolphin-emu.sh"', "options": f'vblank_mode=0 %command% -b -e "{wii_game["launch"]}"', "start_dir": f'"{L}"'}}
    cmd, env, cwd = library.launch_command(taken, real)
    check(cmd[2] == f'vblank_mode=0 "{L}/dolphin-emu.sh" {" ".join(real)} -b -e "{wii_game["launch"]}"',
          f"taken-over EmuDeck card: the arguments go right after its launcher: {cmd[2]}")
    other = {**wii_game, "original": {"exe": '"/usr/bin/es-de"', "options": "", "start_dir": ""}}
    check(library.launch_command(other, real)[0][2] == '"/usr/bin/es-de" ', "a card running something else is left as it is")
    check(library.launch_command(wii_game)[0] == ["bash", str(L / "dolphin-emu.sh"), "-b", "-e", wii_game["launch"]],
          "preset off: Dolphin started as before")
    # a backup left by an earlier version, which changed WiimoteNew.ini, is still put back
    INI.set_value(wm, "Wiimote1", "Source", "2")
    config.save("controller-backup", {"_changes": [{"kind": "ini", "path": str(wm), "key": ["Wiimote1", "Source"], "before": None, "ours": "2"}]})
    PR.apply(wii, os.getpid()); PR.restore()
    check(wm.read_bytes() == emudeck_wm, "an earlier version's change to WiimoteNew.ini is put back at the next launch")
    PR.apply(wii, os.getpid())
    await P.set_preset("wii", False)
    check(wm.read_bytes() == emudeck_wm and PR.launch_args(wii) == [], "turned off: nothing added to Dolphin's command")

    # While the game runs, the launcher checks the Dolphin that really started (its own command line), and who
    # has the Wii Remote sensor open. Fake Dolphins: programs started under a parent, named dolphin-emu.
    await P.set_preset("wii", True)
    PR.CHECK_FIND_FOR, PR.CHECK_SETTLE = 5.0, 0.3
    hid_device("hidraw2", "0003:0000057E:00000306")  # a DolphinBar slot
    sensor = dev / "hidraw2"
    (FAKE / "bin").mkdir(exist_ok=True)
    steam_program = FAKE / "bin/steam"; shutil.copy("/bin/sh", steam_program)  # shows as "steam" to the check
    def fake_dolphin(settings, hold=False):
        """A parent (like EmuDeck's launcher) whose child is called dolphin-emu, with these arguments."""
        script = (f'exec 3<"{sensor}"; ' if hold else "") + "sleep 30; true"
        return subprocess.Popen(["bash", "-c", '( exec -a dolphin-emu /bin/sh -c "$0" "$@" ); true', script, "sh", *settings],
                                start_new_session=True)
    def stop_all(proc):
        os.killpg(proc.pid, 9); proc.wait()  # SIGKILL to the parent, the fake Dolphin and its sleep
    def checked(proc):
        try:
            return PR._dolphin_check(proc.pid)
        finally:
            stop_all(proc)
    rfkill = FAKE / "rfkill/rfkill0"; rfkill.mkdir(parents=True); PR.RFKILL = rfkill.parent
    for k, v in (("type", "bluetooth"), ("name", "hci0"), ("soft", "0"), ("hard", "0")): (rfkill / k).write_text(v + "\n")
    hid_device("hidraw3", "0005:0000057E:00000330")  # a Wii Remote Plus on Bluetooth
    os.environ.update(XDG_CURRENT_DESKTOP="gamescope", ROMM_TEST_SECRET="hunter2")
    before = len(log_records)
    result = checked(fake_dolphin(real, hold=True))
    del os.environ["XDG_CURRENT_DESKTOP"], os.environ["ROMM_TEST_SECRET"]
    check(result == (True, "Dolphin is using real Wii Remotes and has the USB sensor open"),
          f"Dolphin started with the setting and holding the sensor: confirmed ({result})")
    logged = "\n".join(r.getMessage() for r in log_records[before:])
    check("'XDG_CURRENT_DESKTOP': 'gamescope'" in logged and "hunter2" not in logged and "ROMM_TEST_SECRET" not in logged,
          "launch.log gets Dolphin's session variables, and nothing outside the short list")
    check("hci0 soft-blocked=0 hard-blocked=0" in logged and "session: " in logged,
          "…the Bluetooth radio's state, and whether it's Game Mode")
    check(f"{dev}/hidraw3: test (0000057E:00000330) on Bluetooth" in logged and f"{dev}/hidraw2: test" in logged
          and "on USB" in logged and "hidraw0" not in logged,
          "…and every Nintendo device (Bluetooth remote, USB sensor) with its driver and who has it open, nothing else")
    os.mkfifo(FAKE / "wait")  # the fake Steam waits on this, so it has no child of its own holding the sensor too
    other = subprocess.Popen([str(steam_program), "-c", f'exec 3<"{sensor}"; exec 4<>"{FAKE / "wait"}"; read x <&4'],
                             start_new_session=True)
    time.sleep(0.2)
    result = checked(fake_dolphin(real, hold=True))
    stop_all(other)
    check(result and result[0] and "but steam also has the Wii Remote sensor open" in result[1],
          f"another program has the sensor open too: named ({result})")
    result = checked(fake_dolphin(real))
    check(result and result[0] and "hasn't opened the USB sensor yet" in result[1], f"sensor not opened by Dolphin: said so ({result})")
    result = checked(fake_dolphin(["-b", "-e", "game.rvz"]))
    check(result == (False, "Dolphin was started without the real Wii Remote setting, so it uses emulated remotes"),
          f"Dolphin started without the setting (the card ran something else): said so ({result})")
    PR.CHECK_FIND_FOR = 1.0
    quick = subprocess.Popen(["true"]); quick.wait()
    check(PR._dolphin_check(quick.pid) is None, "no Dolphin ever appeared: nothing claimed")
    PR.CHECK_FIND_FOR = 5.0
    # Dolphin's own Wii Remote messages, written to the game's log, are read from where this game's part starts
    game_log = FAKE / "launch.log"
    game_log.write_text("12:00:00:000 Core/HW/WiimoteReal/IOhidapi.cpp:130 N[Wiimote]: Found Wii Remote at /dev/hidraw0\n")
    log_start = game_log.stat().st_size  # (that line was an earlier game's)
    for lines, meaning in [
        ([], "Dolphin hasn't seen a Wii Remote yet"),
        (["Found Wii Remote at /dev/hidraw2: Nintendo RVL-CNT-01 (057e:0306)"], "Dolphin found a Wii Remote"),
        (['Could not connect to Wii Remote at "/dev/hidraw2". Do you have permission to access the device?'],
         "Dolphin isn't allowed to open the Wii Remote sensor"),
        (["Wii remote at /dev/hidraw5 has the Linux 'wiimote' driver attached.", "Found Wii Remote at /dev/hidraw5"],
         "paired with the system's Bluetooth"),
    ]:
        game_log.write_text(game_log.read_text()[:log_start] + "".join(
            f"12:00:01:000 Core/HW/WiimoteReal/x.cpp:1 E[Wiimote]: {line}\n" for line in lines) + "other output\n")
        proc = fake_dolphin(real, hold=True)
        try:
            result = PR._dolphin_check(proc.pid, game_log, log_start)
        finally:
            stop_all(proc)
        check(result and result[0] and meaning in result[1], f"Dolphin's own messages {lines[:1]}: {result}")
    proc = fake_dolphin(["-b", "-e", "game.rvz"])
    try:
        result = PR._dolphin_check(proc.pid, game_log, log_start)
    finally:
        stop_all(proc)
    check(result and not result[0] and "Dolphin" in result[1] and "found" not in result[1],
          f"Dolphin without the setting: no Wii Remote messages expected, none reported ({result})")
    game_log.write_text(game_log.read_text()[:log_start] + "x E[Wiimote]: Found Wii Remote at /dev/hidraw2\n")
    proc = fake_dolphin(real, hold=True)
    PR.check_running(wii, proc.pid, game_log, log_start)
    stop_all(proc)
    popup = json.loads(sorted((config.SETTINGS_DIR / "notify").glob("*.json"))[-1].read_text())
    check(popup["title"] == "Use my real Wii Remotes" and "has the USB sensor open" in popup["body"]
          and "Dolphin found a Wii Remote" in popup["body"]
          and "has the USB sensor open" in config.load(PR.STATUS)["wii"],
          f"the result is a popup during the game and the game page's line: {popup}")
    await P.set_preset("wii", False)
    config.save(MO.CALIBRATION, calibration)
    (DMI / "sys_vendor").write_text("Valve\n"); (DMI / "product_name").write_text("Jupiter\n")
    check(P._preset_info("wii") and P._preset_info("wiiu") is None and P._preset_info("3ds") is None,
          "on another device: the Wii preset is still offered, the Ally motion ones aren't")
    (DMI / "sys_vendor").write_text("ASUSTeK COMPUTER INC.\n"); (DMI / "product_name").write_text("ROG Xbox Ally X RC73XA\n")

    await P.set_preset("switch", False)
    # other devices
    (DMI / "sys_vendor").write_text("Valve\n"); (DMI / "product_name").write_text("Jupiter\n")
    check((await P.game(70))["preset"] is None, "no Ally preset on other devices")
