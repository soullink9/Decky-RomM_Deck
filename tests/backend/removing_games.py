"""Remove from this PC and its safety checks, Switch updates & DLC, and games kept in folders."""
from backend.harness import *
from romm_deck import saves as S


async def run():
    # ---- Remove from this PC ----
    r = await P.uninstall(2)
    check(r["ok"] and not (ROMS / "psx/Final Fantasy VII (USA)").exists() and "2" not in config.load("installed"),
          f"remove: game folder deleted ({r})")

    srm_path = RA / "saves/Pokemon Emerald (USA).srm"
    srm_path.write_text("unsynced progress!")  # played since the last sync
    M.FAIL_UPLOADS[0] = True
    r = await P.uninstall(1)
    M.FAIL_UPLOADS[0] = False
    check(not r["ok"] and srm_path.read_text() == "unsynced progress!" and (ROMS / "gba/Pokemon Emerald (USA).gba").exists()
          and "1" in config.load("installed"), f"upload fails: nothing deleted ({r.get('error')})")

    with S._locked() as st:  # a file on RomM that differs (e.g. the last upload was cut off)
        pass
    r = await P.uninstall(1)
    on_romm = next(a for a in M.ASSETS["saves"] if a["rom_id"] == 1 and a["file_name"] == "Pokemon Emerald (USA).srm")
    check(r["ok"] and r["app_id"] == 4000001 and on_romm["data"] == b"unsynced progress!"
          and not srm_path.exists() and not (RA / "states/Pokemon Emerald (USA).state1").exists()
          and not (ROMS / "gba/Pokemon Emerald (USA).gba").exists() and "1" not in config.load("sync"),
          f"remove: final push, then saves, states, game and sync history deleted ({r})")
    check(not (config.DATA_DIR / "shots/1").exists(), "…and its Steam page's screenshot copies")

    # shared memory card used by another game stays
    shared = HOME / ".local/share/duckstation/memcards/shared_card_1.mcd"; shared.write_text("all PS1 games")
    sync = config.load("sync"); sync["5"]["files"]["saves"].append("duckstation-memcards/shared_card_1.mcd"); config.save("sync", sync)
    r = await P.uninstall(5)
    check(r["ok"] and shared.exists() and r["kept"] == ["shared_card_1.mcd"]
          and not (HOME / ".local/share/duckstation/memcards/Crash (USA)_1.mcd").exists(), f"shared memory card kept: {r}")
    check(any(a["file_name"] == "duckstation-saves.romm.zip" and a["rom_id"] == 5 for a in M.ASSETS["saves"]), "…and its saves are on RomM")

    # RomM unreachable: nothing deleted
    good = config.load("settings"); config.save("settings", {"url": "http://127.0.0.1:9", "token": "rmm_x"})
    r = await P.uninstall(3)
    config.save("settings", good)
    check(not r["ok"] and "3" in config.load("installed") and (DOL / "GC/USA/Card A/01-GZLE-gczelda.gci").exists(), f"RomM offline: nothing deleted ({r['error'][:40]})")
    # the Wii save folder left empty is tidied, GC/Wii roots kept
    r = await P.uninstall(3)
    check(r["ok"] and r["app_id"] == 6000003 and not (DOL / "Wii/title/00010000").exists() and (DOL / "Wii/title").exists() and (DOL / "GC").exists(),
          f"Dolphin: emptied save folders removed, emulator folders kept ({r['deleted']})")
    check(await P.match_app(4000001, "", "") is None, "removed game's card no longer matches")
    # ---- a game's RomM entry deleted (duplicate with a broken file); the right one has another id ----
    await P.set_app_id(4, 7000004)
    M.ROMS[60] = {**M.ROMS[4], "id": 60}; M.CONTENT[60] = M.CONTENT[4]; del M.ROMS[4]
    g = await P.game(4)
    check(g.get("id") == 60 and g["installed"] and g["app_id"] == 7000004, f"opening the game relinks it to the RomM entry with the same file: {g}")
    inst = config.load("installed")
    check("4" not in inst and inst["60"]["app_id"] == 7000004 and config.load("moved") == {"4": "60"}, "card, settings and id moved over")
    check(await P.match_app(7000004, "", "") == 60 and await P.match_app(1, "/usr/bin/python3", '"x/romm_launch.py" 4') == 60,
          "the Steam card (still saying 4) now opens the new entry")
    launch(4, play="save", save="relinked")
    z = [a for a in M.ASSETS["saves"] if a["rom_id"] == 60 and a["file_name"] == "ryujinx-saves.romm.zip"]
    check(z and "ryubing-save/0000000000000013/0/progress.dat" in zipfile.ZipFile(io.BytesIO(z[-1]["data"])).namelist(),
          "launching the old card pushes every save to the new entry (nothing skipped as 'already synced')")

    # found by a scan instead; and one with no replacement
    M.ROMS[61] = {**M.ROMS[7], "id": 61}; del M.ROMS[7]
    del M.ROMS[6]
    r = await P.scan()
    check(r["relinked"] == ["Pokemon Platinum"] and r["lost"] == ["Some Pico Game"] and "61" in config.load("installed"),
          f"scan relinks moved games and reports ones RomM no longer has: {r}")
    g = await P.game(6)
    check(g["installed"] and "no longer has" in g["offline"], f"a game RomM lost still opens, and says so plainly: {g}")

    # ---- Switch games RomM keeps as base + update + DLC files ----
    def sw(id, name, base, upd, dlc):
        files = [dict(file_name=base, category="game"), dict(file_name=upd, category="update"), dict(file_name=dlc, category="dlc")]
        r = {**M.rom(id, name, "switch", "switch", name, "", multi=True), "files": files, "title_id": None}
        M.ROMS[id] = r
        M.CONTENT[id] = M.zipped({base: b"base", upd: b"update", dlc: b"dlc", f"{name}.m3u": "\n".join([base, upd, dlc]).encode()})
    sw(70, "Super Mario Odyssey", "Super Mario Odyssey [0100000000010000][v0].nsp",
       "Super Mario Odyssey [0100000000010800][v262144].nsp", "Super Mario Odyssey (DLC) [0100000000011001].nsp")
    sw(71, "Kirby", "Kirby [01004D300C5AE000][v0].nsp", "Kirby [01004D300C5AE800][v65536].nsp", "Kirby (Expansion) [01004D300C5AF001].nsp")
    sdir = ROMS / "switch"
    (sdir / "Super Mario Odyssey [0100000000010000][v0].nsp").write_bytes(b"base")      # as EmuDeck users keep them:
    (sdir / "Super Mario Odyssey [0100000000010800][v262144].nsp").write_bytes(b"upd")  # loose files side by side
    games = config.load("installed"); games.pop("70", None); config.save("installed", games)
    upd = sdir / "Super Mario Odyssey [0100000000010800][v262144].nsp"
    rid = await P.match_app(8000070, f'"{L}/ryujinx.sh"', f'--fullscreen "{upd}"')
    g = config.load("installed").get("70", {})
    check(rid == 70 and g.get("launch", "").endswith("[0100000000010000][v0].nsp"),
          f"a card pointing at the update file is matched to the game, which launches the base file ({rid}, {g.get('launch')})")
    plat = {r["name"]: r["installed"] for r in await P.roms("platform", 4)}
    check(plat.get("Super Mario Odyssey") is True and plat.get("Kirby") is False, f"platform list knows it's on the PC: {plat}")
    # saves found via the base title id taken from the file name
    write_save_index([save_index_entry(0x0100000000010000, 1, 0x30)])
    (RYU_FP / "bis/user/save/0000000000000030/0").mkdir(parents=True); (RYU_FP / "bis/user/save/0000000000000030/0/game.bin").write_text("odyssey")
    r = await P.game_saves(70, "push")
    z = [a for a in M.ASSETS["saves"] if a["rom_id"] == 70]
    check(r["ok"] and z and "ryubing-save/0000000000000030/0/game.bin" in zipfile.ZipFile(io.BytesIO(z[-1]["data"])).namelist(),
          f"Switch saves found from the file name's title id ({r})")
    await P.download(71); await wait_downloads()
    g = config.load("installed")["71"]
    check(g["launch"].endswith("Kirby/Kirby [01004D300C5AE000][v0].nsp"), f"downloaded multi-file game launches the base game, not DLC: {g['launch']}")

    # ---- named differently on the PC than in RomM ----
    M.ROMS[80] = {**M.rom(80, "Pokémon Scarlet", "switch", "switch", "Pokemon Scarlet (USA).xci", "xci"), "title_id": "0100A3D008C5C000"}
    M.ROMS[81] = {**M.rom(81, "The Legend of Zelda: Echoes of Wisdom", "switch", "switch", "zelda-eow.nsp", "nsp"), "title_id": None}
    M.ROMS[82] = {**M.rom(82, "Mario Kart 8", "switch", "switch", "MK8.nsp", "nsp"), "title_id": None}
    (sdir / "Pokemon Violet-Scarlet whatever [0100A3D008C5C800][v65536].nsp").write_bytes(b"x")  # only the title id matches
    (sdir / "Legend of Zelda - Echoes of Wisdom, The [01008CF01BAAC000][v0].nsp").write_bytes(b"x")
    (sdir / "Mario Kart 8 (USA).nsp").write_bytes(b"x"); (sdir / "Mario Kart 8 (EUR).nsp").write_bytes(b"x")  # two fit: don't guess
    M.ROMS[83] = {**M.rom(83, "Metroid Dread", "switch", "switch", "dread.xci", "xci"), "title_id": "010093801237C000"}
    (sdir / "MD [010093801237C000][v0].nsp").write_bytes(b"x"); (sdir / "MD [010093801237C800][v3].nsp").write_bytes(b"x")
    plat = {r["name"]: r["installed"] for r in await P.roms("platform", 4)}
    check(config.load("installed")["83"]["launch"].endswith("MD [010093801237C000][v0].nsp"), "with base + update tagged, the base file is picked")
    check(plat["Pokémon Scarlet"] and plat["The Legend of Zelda: Echoes of Wisdom"] and not plat["Mario Kart 8"],
          f"loose matches by title id and simplified name, never a guess between two: {plat}")

    # ======== deletion safety ========
    removed_log = HOME / "homebrew/logs/romm-deck/removed.log"
    nds = ROMS / "nds"
    M.ROMS[91] = M.rom(91, "Safety DS", "nds", "nds", "Safety DS.nds", "nds"); M.CONTENT[91] = b"SAFE"
    await P.download(91); await wait_downloads()
    launch(91, play="busy", save="s1")
    files = config.load("sync")["91"]["files"]["saves"]
    check(files == ["rom-folder/Safety DS.sav"], f"a session only claims the game's own save, not another game's ROM or save: {files}")
    launch_log = (HOME / "homebrew/logs/romm-deck/launch.log").read_text()
    check("Another Game.sav changed while Safety DS ran, but isn't counted as its save" in launch_log,
          "a changed file that isn't counted as the game's save is logged, with why")
    r = await P.uninstall(91)
    check(r["ok"] and not (nds / "Safety DS.nds").exists() and not (nds / "Safety DS.sav").exists()
          and (nds / "Another Game.nds").exists() and (nds / "Another Game.sav").exists() and (nds / "Safety DS_2.sav.bak").exists(),
          f"removing it deletes only its ROM and its save; the other game's files stay ({r})")
    log = removed_log.read_text()
    check("Safety DS.nds" in log and "Safety DS.sav" in log and "Another Game" not in log, "every deleted file is in removed.log")

    # the same file claimed by two RomM entries (a duplicate in RomM)
    gba = ROMS / "gba"; (gba / "Dup Game.gba").write_bytes(b"x")
    M.ROMS[92] = M.rom(92, "Dup Game", "gba", "gba", "Dup Game.gba", "gba")
    M.ROMS[93] = M.rom(93, "Dup Game", "gba", "gba", "Dup Game.gba", "gba")
    listed = {r["id"]: r["installed"] for r in await P.roms("platform", 1) if r["name"] == "Dup Game"}
    check(sorted(listed.values()) == [False, True], f"a file is linked to only one of two duplicate RomM entries: {listed}")
    owner = [k for k, v in listed.items() if v][0]; other = [k for k, v in listed.items() if not v][0]
    games = config.load("installed"); games[str(other)] = {**games[str(owner)]}; config.save("installed", games)  # (a hand-edited or damaged installed.json)
    r = await P.uninstall(other)
    check(not r["ok"] and "also holds" in r["error"] and (gba / "Dup Game.gba").exists(), f"…and if both claim it, Remove refuses: {r.get('error')}")
    games = config.load("installed"); del games[str(other)]; config.save("installed", games)

    # a game recorded as a whole platform folder (should never happen; must still be harmless)
    games = config.load("installed"); games["94"] = {**games[str(owner)], "name": "Broken", "path": str(gba), "launch": str(gba / "Dup Game.gba")}
    config.save("installed", games)
    M.ROMS[94] = M.rom(94, "Broken", "gba", "gba", "gba", "")
    r = await P.uninstall(94)
    check(not r["ok"] and "platform folder" in r["error"] and (gba / "Dup Game.gba").exists() and (gba / "Metroid Fusion (USA).gba").exists(),
          f"a platform folder is never deleted: {r.get('error')}")
    check(await P.match_app(9999, '"/x/retroarch.sh"', f'-L c.so "{gba / "Metroid Fusion (USA).gba"}"') != 94,
          "a card inside that folder isn't mistaken for it")
    games = config.load("installed"); del games["94"]; config.save("installed", games)

    check(not S._named_after("Sonic_2.srm", {"path": "/r/Sonic.gba", "launch": "/r/Sonic.gba"})
          and S._named_after("Sonic.srm", {"path": "/r/Sonic.gba", "launch": "/r/Sonic.gba"})
          and S._named_after("Sonic_1.mcd", {"path": "/r/Sonic.cue", "launch": "/r/Sonic.cue"}), "'Sonic' doesn't claim 'Sonic_2.srm'")

    # linking: a game kept in a sub-folder
    (sdir / "Sub Folder").mkdir(); (sdir / "Sub Folder" / "Bayonetta 3.nsp").write_bytes(b"x")
    M.ROMS[95] = {**M.rom(95, "Bayonetta 3", "switch", "switch", "Bayonetta 3.nsp", "nsp"), "title_id": None}
    plat = {r["name"]: r["installed"] for r in await P.roms("platform", 4)}
    check(plat["Bayonetta 3"], "a game in a sub-folder of roms/switch is found")

    # ======== Switch updates & DLC in their own folder ========
    extras = HOME / "Games/SwitchExtras"
    (RYU_FP / "Config.json").write_text(json.dumps({"autoload_dirs": [str(extras)], "game_dirs": []}))
    o = await P.options()
    o = {k: o[k] for k in ("steam_pages", "switch_extras_dir", "switch_extras_dir_from_ryujinx")}
    check(o == {"steam_pages": True, "switch_extras_dir": str(extras), "switch_extras_dir_from_ryujinx": True}, f"folder found in Ryujinx's settings: {o}")
    def sw2(id, name, files):  # files: [(file name, category, bytes)]
        fl = []
        for i, (fname, cat, data) in enumerate(files):
            fid = id * 100 + i; M.FILES[fid] = data
            fl.append(dict(id=fid, file_name=fname, category=cat, file_size_bytes=len(data)))
        M.ROMS[id] = {**M.rom(id, name, "switch", "switch", name, "", multi=True), "files": fl, "title_id": None}
    sw2(100, "Splatoon 3", [("Splatoon 3 [0100C2500FC20000][v0].nsp", "game", b"B" * 3000),
                            ("Splatoon 3 [0100C2500FC20800][v9].nsp", "update", b"U" * 2000),
                            ("Splatoon 3 Expansion [0100C2500FC21001].nsp", "dlc", b"D" * 1000)])
    events.clear(); M.FILE_REQUESTS.clear()
    await P.download(100); await wait_downloads()
    g = config.load("installed")["100"]
    check((sdir / "Splatoon 3 [0100C2500FC20000][v0].nsp").read_bytes() == b"B" * 3000 and not (sdir / "Splatoon 3").exists()
          and g["launch"].endswith("Splatoon 3 [0100C2500FC20000][v0].nsp"), "base game goes straight into roms/switch")
    check(sorted(p.name for p in extras.iterdir()) == ["Splatoon 3 Expansion [0100C2500FC21001].nsp", "Splatoon 3 [0100C2500FC20800][v9].nsp"]
          and len(g["extras"]) == 2, "update and DLC go into the Ryujinx folder")
    pcts = [e[2] for e in events if e[0] == "progress"]
    check(pcts == sorted(pcts) and pcts[-1] == 100 and any(40 < p < 60 for p in pcts), f"one progress bar across all three files: {pcts[:3]}…{pcts[-3:]}")
    done = [e for e in events if e[0] == "downloaded"][-1][2]
    check(done["ok"] and done["extras"] == 2, f"download reports the extras: {done}")
    gp = await P.game(100)
    check(gp["extras"] == 2 and gp["extras_on_pc"] == 2 and gp["extras_dir"] == str(extras), f"game page knows: {gp}")
    # a game already on the PC: just its updates & DLC
    sw2(101, "Pikmin 4", [("Pikmin 4 [0100B7C00933A000][v0].nsp", "game", b"P"), ("Pikmin 4 [0100B7C00933A800][v2].nsp", "update", b"UU")])
    (sdir / "Pikmin 4 [0100B7C00933A000][v0].nsp").write_bytes(b"P")
    await P.game(101)  # links it
    M.FILE_REQUESTS.clear()
    await P.download_extras(101); await wait_downloads()
    check(M.FILE_REQUESTS == ["Pikmin 4 [0100B7C00933A800][v2].nsp"] and (extras / "Pikmin 4 [0100B7C00933A800][v2].nsp").exists(),
          "Download updates & DLC fetches only those, for a game already here")
    M.FILE_REQUESTS.clear(); await P.download_extras(101); await wait_downloads()
    check(M.FILE_REQUESTS == [], "…and skips ones already there")
    # a file already in the folder that this game didn't download: never replaced, never its own
    (extras / "Squatter.nsp").write_bytes(b"theirs"); (extras / "Same Size.nsp").write_bytes(b"SS")
    sw2(102, "Squat", [("Squat [0100B7C00933B000][v0].nsp", "game", b"Q"), ("Squatter.nsp", "dlc", b"mine!!!"), ("Same Size.nsp", "update", b"ZZ")])
    (sdir / "Squat [0100B7C00933B000][v0].nsp").write_bytes(b"Q")
    await P.game(102); M.FILE_REQUESTS.clear()
    await P.download_extras(102); await wait_downloads()
    g = config.load("installed").get("102", {})
    check((extras / "Squatter.nsp").read_bytes() == b"theirs" and M.FILE_REQUESTS == [] and not g.get("extras"),
          f"updates & DLC already in the folder aren't replaced or taken as this game's: {g.get('extras')}")
    (extras / "Squatter.nsp").unlink(); (extras / "Same Size.nsp").unlink()
    # Remove cleans up only its own updates & DLC
    (extras / "Someone else's update.nsp").write_bytes(b"x")
    r = await P.uninstall(100)
    left = sorted(p.name for p in extras.iterdir())
    check(r["ok"] and left == ["Pikmin 4 [0100B7C00933A800][v2].nsp", "Someone else's update.nsp"]
          and not (sdir / "Splatoon 3 [0100C2500FC20000][v0].nsp").exists(), f"Remove deletes its own update & DLC only: {left}")
    check("update/DLC of Splatoon 3" in removed_log.read_text(), "…and logs them")
    # the setting: change it, and it survives re-pairing
    await P.set_option("switch_extras_dir", str(HOME / "Mine"))
    await P.connect(URL, M.TOKEN)
    o = await P.options()
    o = {k: o[k] for k in ("steam_pages", "switch_extras_dir", "switch_extras_dir_from_ryujinx")}
    check(o == {"steam_pages": True, "switch_extras_dir": str(HOME / "Mine"), "switch_extras_dir_from_ryujinx": False}, f"your own folder wins, and survives re-pairing: {o}")

    # ======== a game RomM keeps in its own folder (one file inside, entry named after the folder) ========
    M.ROMS[110] = {**M.rom(110, "Astral Chain", "switch", "switch", "Astral Chain", ""), "title_id": None,
                   "files": [dict(id=11000, file_name="Astral Chain [01007300020FA000][v0].nsp", category="game", file_size_bytes=4)]}
    M.CONTENT[110] = b"NSP!"
    await P.download(110); await wait_downloads()
    g = config.load("installed")["110"]
    check(g["launch"].endswith("roms/switch/Astral Chain [01007300020FA000][v0].nsp") and not (sdir / "Astral Chain").exists(),
          f"downloaded under its real file name, with the extension: {g['launch']}")

    # ======== PS3 folder games (e.g. homebrew), started by EmuDeck's card via the EBOOT.BIN inside ========
    ps3 = ROMS / "ps3"
    def ps3_game(folder):
        usr = ps3 / folder / "PS3_GAME/USRDIR"; usr.mkdir(parents=True)
        (usr / "EBOOT.BIN").write_bytes(b"SCE"); (ps3 / folder / "PS3_GAME/PARAM.SFO").write_bytes(b"PSF")
        return usr / "EBOOT.BIN"
    def ps3_rom(id, name, folder):
        files = [{"id": id * 10 + i, "file_name": n, "file_path": f"ps3/{folder}/{p}", "file_size_bytes": 3, "category": None}
                 for i, (p, n) in enumerate([("PS3_GAME/USRDIR", "EBOOT.BIN"), ("PS3_GAME", "PARAM.SFO")])]
        M.ROMS[id] = {**M.rom(id, name, "ps3", "ps3", folder, "", multi=True), "files": files}
    eboot = ps3_game("Homebrew Thing"); ps3_rom(130, "Homebrew Thing", "Homebrew Thing")
    card = (f'"{L}/rpcs3.sh"', f'--no-gui "{eboot}"')
    rid = await P.match_app(6000130, *card)
    g = config.load("installed").get("130", {})
    check(rid == 130 and g.get("path") == str(ps3 / "Homebrew Thing") and g.get("launch") == str(eboot),
          f"EmuDeck's PS3 card (starts the EBOOT.BIN deep inside the folder) is matched to the game: {rid}, {g.get('launch')}")
    check(await P.match_app(6000130, *card) == 130, "…and found straight away next time")
    # named a bit differently on the PC (tags, ".ps3" folder): still found, when only one folder fits
    ps3_game("Another Homebrew (v1.2) [Homebrew].ps3"); ps3_rom(131, "Another Homebrew", "Another Homebrew")
    found = await asyncio.to_thread(library.find_existing, [M.ROMS[131]])
    g = config.load("installed").get("131", {})
    check(131 in found and g.get("path", "").endswith("Another Homebrew (v1.2) [Homebrew].ps3") and g.get("launch", "").endswith("EBOOT.BIN"),
          f"a PS3 game folder named differently on the PC is found and launches its EBOOT.BIN: {g.get('path')}")
    ps3_game("Another Homebrew (Copy)")
    library._listings.clear()
    games = config.load("installed"); games.pop("131"); config.save("installed", games)
    found = await asyncio.to_thread(library.find_existing, [M.ROMS[131]])
    check(131 not in found, "…but with two folders that could both be it, it doesn't guess")
