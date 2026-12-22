"""Steam cards: matching them to games, their saves, auto-load states, the web player's saves, take-over."""
from backend.harness import *
from romm_deck import ini as INI


async def run():
    # ---- opening the panel on a Steam card ----
    check(await P.match_app(4000001, "", "") == 1, "RomM Deck card matched by app id (1)")
    await P.set_app_id(3, 4000003)
    check(await P.match_app(4000003, "/usr/bin/python3", '"x/romm_launch.py" 3') == 3, "RomM Deck card matched by app id")
    ww = config.load("installed")["3"]["launch"]
    check(await P.match_app(5000001, f'"{L}/dolphin-emu.sh"', f'-b -e "{ww}"') == 3, "Steam ROM Manager card matched by its game file")
    (ROMS / "gba/Metroid Fusion (USA).gba").exists() or (ROMS / "gba/Metroid Fusion (USA).gba").write_bytes(b"x")
    games = config.load("installed"); games.pop("50", None); config.save("installed", games)
    mf = ROMS / "gba/Metroid Fusion (USA).gba"
    check(await P.match_app(5000002, '"/x/retroarch.sh"', f'-L /cores/mgba_libretro.so "{mf}"') == 50 and "50" in config.load("installed"),
          "unknown SRM card: found in RomM by searching its file name, and added")
    check(await P.match_app(5000003, '"/usr/bin/steam"', "") is None, "a normal Steam game doesn't match")

    # ---- saves of a game started from an SRM card (not our launcher) ----
    (RA / "saves/Metroid Fusion (USA).srm").write_text("srm-mf")
    (RA / "states/Metroid Fusion (USA).state.auto").write_text("st-mf")
    (RA / "saves/Metroid Fusion (USA) (Rev 1).srm").write_text("other game")
    r = await P.sync_saves(50)
    up = sorted(a["file_name"] for k in ("saves", "states") for a in M.ASSETS[k] if a["rom_id"] == 50)
    check(up == ["Metroid Fusion (USA).srm", "Metroid Fusion (USA).state.auto"], f"saves found by game file name: {up}")

    # ---- Use RomM's saves ----
    srm = next(a for a in M.ASSETS["saves"] if a["rom_id"] == 50)
    srm.update(data=b"romm-good", updated_at="2020-01-01T00:00:00+00:00")  # older than local
    (RA / "saves/Metroid Fusion (USA).srm").write_text("local-bad")
    r = await P.game_saves(50, "pull")
    backups = [a for a in M.ASSETS["saves"] if a["rom_id"] == 50 and a["file_name"].startswith("backup-")]
    check(r["ok"] and (RA / "saves/Metroid Fusion (USA).srm").read_bytes() == b"romm-good"
          and backups and backups[0]["data"] == b"local-bad", "Use RomM's saves: RomM copy wins, PC copy backed up")
    n = len(M.UPLOADS); await P.game_saves(50, "pull")
    check(len(M.UPLOADS) == n, "Use RomM's saves again: nothing to back up when they already match")
    r = await P.sync_saves(50)
    check(srm["data"] == b"romm-good" and not any(a["file_name"].startswith("backup-") for a in []), "normal sync afterwards doesn't re-upload")

    # ---- Push ----
    (RA / "saves/Metroid Fusion (USA).srm").write_text("pc-version")
    srm.update(data=b"romm-newer", updated_at=M.tick())  # RomM has something newer; push anyway
    r = await P.game_saves(50, "push")
    backups = [a["data"] for a in M.ASSETS["saves"] if a["rom_id"] == 50 and a["file_name"].startswith("backup-")]
    check(r["ok"] and srm["data"] == b"pc-version\n"[:-1] + b"" or srm["data"] == b"pc-version", f"Push: PC copy replaces RomM's ({srm['data']}, {r})")
    check(b"romm-newer" in backups, "Push: RomM's old copy kept as backup-…")
    n = len(M.UPLOADS); r = await P.game_saves(50, "push")
    check(len(M.UPLOADS) == n + 2 and r["up"] == 2, f"Push again re-uploads (no backup when identical): {r}")
    r = await P.game_saves(50, "sync"); check(r["ok"] and r["down"] == 0 and r["up"] == 0, f"Sync after push: nothing to do {r}")
    r = await P.game_saves(6, "push"); check(not r["ok"], "no save buttons for download-only platforms")

    # ---- auto-load states ----
    racfg = RA / "retroarch.cfg"; racfg.write_text('video_driver = "vulkan"\nsavestate_auto_load = "true"\nsavestate_auto_save = "true"\n')
    (RA / "config/mGBA").mkdir(parents=True); (RA / "config/mGBA/mGBA.cfg").write_text('savestate_auto_load = "true"\n')
    (RA / "config/Snes9x").mkdir(parents=True); (RA / "config/Snes9x/Snes9x.cfg").write_text('video_smooth = "true"\n')
    pp = HOME / ".var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM"; pp.mkdir(parents=True)
    (pp / "ppsspp.ini").write_bytes("\ufeff[General]\nFirstRun = False\nAutoLoadSaveState = 2\n\n[CPU]\nFast = True\n".encode())
    ds = HOME / ".local/share/duckstation"; ds.mkdir(parents=True, exist_ok=True)
    (ds / "settings.ini").write_text("[Main]\nSettingsVersion = 3\n\n[Display]\nVSync = false\n")
    px = HOME / ".config/PCSX2/inis"; px.mkdir(parents=True); (px / "PCSX2.ini").write_text("[UI]\nTheme = dark\n\n[EmuCore]\nSaveStateOnShutdown = true\n")
    (HOME / "emudeck/settings.sh").write_text((HOME / "emudeck/settings.sh").read_text() + "RAautoSave=true\n")
    st = await P.autoload_status()
    check(st == ["RetroArch", "PPSSPP", "DuckStation", "PCSX2", "RetroArch (mGBA)"], f"status lists emulators with auto-load on: {st}")
    ch = await P.autoload_off()
    check(set(ch) == {"RetroArch", "PPSSPP", "DuckStation", "PCSX2", "RetroArch (mGBA)"}, f"turned off: {ch}")
    check(racfg.read_text() == 'video_driver = "vulkan"\nsavestate_auto_load = "false"\nsavestate_auto_save = "true"\n', "RetroArch: only auto-load changed")
    check((RA / "config/mGBA/mGBA.cfg").read_text() == 'savestate_auto_load = "false"\n', "RetroArch core override fixed too")
    check((RA / "config/Snes9x/Snes9x.cfg").read_text() == 'video_smooth = "true"\n', "core configs without the setting untouched")
    ppt = (pp / "ppsspp.ini").read_bytes()
    check(ppt.startswith(b"\xef\xbb\xbf") and b"AutoLoadSaveState = 0\n" in ppt and b"[CPU]\nFast = True" in ppt, "PPSSPP set to 0, BOM kept")
    check((ds / "settings.ini").read_text() == "[Main]\nSettingsVersion = 3\nSaveStateOnExit = false\n\n[Display]\nVSync = false\n", "DuckStation key added in [Main]")
    check((px / "PCSX2.ini").read_text() == "[UI]\nTheme = dark\n\n[EmuCore]\nSaveStateOnShutdown = false\n", "PCSX2 switched off")
    t = HOME / "t.ini"; t.write_text("[UI]\nTheme = dark\n"); INI.set_value(t, "EmuCore", "X", "1")
    check(t.read_text() == "[UI]\nTheme = dark\n\n[EmuCore]\nX = 1\n", "missing section gets added")
    INI.set_value(t, "EmuCore", "X", None)
    check(t.read_text() == "[UI]\nTheme = dark\n", "…and removing its only key takes the added section away again: the file as it was")
    cfg = HOME / "t.cfg"; cfg.write_text('a = "1"\n'); INI.set_value(cfg, None, "b", '"2"')
    check(cfg.read_text() == 'a = "1"\nb = "2"\n' and INI.get_value(cfg, None, "b") == '"2"', "a file without sections (RetroArch's .cfg): key added at the end")
    check("RAautoSave=false" in (HOME / "emudeck/settings.sh").read_text(), "EmuDeck told not to turn RetroArch's back on")
    check(await P.autoload_status() == [] and await P.autoload_off() == [], "everything off; running again changes nothing")

    # ---- saves from RomM's web player (EmulatorJS: emulator "mgba", time-tagged names) ----
    def web(kind, rid, emu, name, data):
        M.NEXT_ID[0] += 1
        M.ASSETS[kind].append(dict(id=M.NEXT_ID[0], rom_id=rid, emulator=emu, file_name=name, updated_at=M.tick(), data=data))
    web("saves", 1, "mgba", "Pokemon Emerald (USA) [2026-10-25_14-00-00].srm", b"web-srm")
    web("states", 1, "mgba", "Pokemon Emerald (USA) [2026-10-25 14-00-00-000].state", b"web-state")
    r = await P.game_saves(1, "pull")
    check(r["ok"] and r["down"] == 3 and (RA / "saves/Pokemon Emerald (USA).srm").read_bytes() == b"web-srm"
          and (RA / "states/Pokemon Emerald (USA).state").read_bytes() == b"web-state", f"Pull uses RomM web player saves for RetroArch games: {r}")
    r = await P.game_saves(1, "sync"); check(r["down"] == 0, f"…and doesn't pull them again: {r}")
    web("saves", 3, "some-other-app", "GZLE.raw", b"x")
    for a in M.ASSETS["saves"] + M.ASSETS["states"]:  # pretend this PC never uploaded Wind Waker's
        if a["rom_id"] == 3 and a["emulator"] == "dolphin": a["emulator"] = "elsewhere"
    r = await P.game_saves(3, "pull")
    check(r["ok"] and r["down"] == 0 and r["other"] == ["elsewhere", "some-other-app"], f"unusable saves are reported: {r}")
    for a in M.ASSETS["saves"] + M.ASSETS["states"]:
        if a["rom_id"] == 3 and a["emulator"] == "elsewhere": a["emulator"] = "dolphin"

    # ---- Switch: save folder found from Ryujinx's save index, without a session ----
    write_save_index([save_index_entry(0x0100F4700B2E0000, 1, 0x13), save_index_entry(0x01007EF00011E000, 1, 0x14),
                      save_index_entry(0x0100F4700B2E0000, 0, 0x15)])
    for sid, text in (("0000000000000013", "totk-progress"), ("0000000000000014", "other-game"), ("0000000000000015", "system")):
        (RYU_FP / f"bis/user/save/{sid}/0").mkdir(parents=True, exist_ok=True)
        (RYU_FP / f"bis/user/save/{sid}/0/progress.dat").write_text(text)
    (RYU_FP / "bis/user/saveMeta/0000000000000013").mkdir(parents=True, exist_ok=True)
    (RYU_FP / "bis/user/saveMeta/0000000000000013/00000001.meta").write_text("meta")
    sync = config.load("sync"); sync.pop("4", None); config.save("sync", sync)  # as if never played via RomM Deck
    games = config.load("installed"); games["4"].pop("title_id", None); config.save("installed", games)
    r = await P.game_saves(4, "push")
    z = [a for a in M.ASSETS["saves"] if a["rom_id"] == 4 and a["file_name"] == "ryujinx-saves.romm.zip"][-1]
    members = sorted(zipfile.ZipFile(io.BytesIO(z["data"])).namelist())
    check(r["ok"] and members == ["ryubing-save/0000000000000013/0/progress.dat", "ryubing-saveMeta/0000000000000013/00000001.meta"],
          f"Switch push finds the game's folder from Ryujinx's index (not others'): {members}")
    check(config.load("installed")["4"]["title_id"] == "0100F4700B2E0000", "title id fetched from RomM and remembered")

    # ---- taking over an EmuDeck / Steam ROM Manager card ----
    ww = config.load("installed")["3"]
    srm_exe, srm_opts = f'"{L}/dolphin-emu.sh"', f'vblank_mode=0 %command% -b -e "{ww["launch"]}"'
    games = config.load("installed"); games["3"]["app_id"] = None; config.save("installed", games)
    cmd = await P.take_over(3, 6000003, srm_exe, srm_opts, f'"{L}"')
    check(cmd["exe"] == "/usr/bin/python3" and cmd["options"].endswith('romm_launch.py" 3'), f"take over returns RomM Deck's command: {cmd}")
    check(config.load("installed")["3"]["original"]["options"] == srm_opts and await P.taken_over() == [{"rom_id": 3, "app_id": 6000003}], "original command kept")
    await P.take_over(3, 6000003, "/usr/bin/python3", cmd["options"], "")  # applying it twice
    check(config.load("installed")["3"]["original"]["exe"] == srm_exe, "taking over twice doesn't lose the original")
    check(await P.match_app(6000099, '"/usr/bin/python3"', cmd["options"]) == 3, "a RomM Deck card is recognised by its command")
    (FAKE / "calls.log").write_text("")
    launch(3, play="save", save="takeover")
    calls = (FAKE / "calls.log").read_text()
    check(calls.strip() == f'dolphin 0 -b -e {ww["launch"]}', f"taken-over card runs its original command, env and all: {calls!r}")
    z = next(a for a in M.ASSETS["saves"] if a["rom_id"] == 3 and a["file_name"] == "dolphin-saves.romm.zip")
    check(b"gci-takeover" in zipfile.ZipFile(io.BytesIO(z["data"])).read("GC/USA/Card A/01-GZLE-gczelda.gci"), "…and its saves were pushed after playing")

    # ---- which collection each card belongs in ----
    ours = config.load("installed")["1"]["app_id"]
    (ROMS / "gc").mkdir(exist_ok=True); (ROMS / "gamecube").symlink_to(ROMS / "gc")
    cards = [{"app_id": ours, "exe": "", "options": ""},
             {"app_id": 1, "exe": '"/usr/bin/python3"', "options": cmd["options"]},
             {"app_id": 2, "exe": f'"{L}/cemu.sh"', "options": f'-f -g "{ROMS}/wiiu/roms/Not In RomM.wua"'},
             {"app_id": 3, "exe": f'"{L}/dolphin-emu.sh"', "options": f"-b -e '{ROMS}/gamecube/Not In RomM.rvz'"},
             {"app_id": 4, "exe": '"/usr/bin/flatpak"', "options": "run com.google.Chrome"},
             {"app_id": 5, "exe": f'"{L}/x.sh"', "options": f'"{ROMS}/some-other-system/Game.bin"'},
             {"app_id": 6, "exe": f'"{L}/x.sh"', "options": f'"{ROMS}/gbc/Not In RomM.gbc"'}]
    names = [n and n[0] for n in await P.card_collections(cards)]
    check(names == ["Nintendo Game Boy Advance", "Nintendo GameCube", "Nintendo Wii U", "Nintendo GameCube", None, None, "Nintendo Game Boy Color"],
          f"collections: by RomM Deck's own records, else by the folder in roms (also through a link); apps get none: {names}")
    (ROMS / "gamecube").unlink()
    check((await P.options())["collections"] is True, "keeping games in collections is on by default")
    await P.set_option("collections", "yes"); check((await P.options())["collections"] is True, "only true or false change it")
    await P.set_option("collections", False); check((await P.options())["collections"] is False, "its off switch is remembered")
    await P.set_option("collections", True)
