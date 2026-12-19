"""Saves and states going to and from RomM, per emulator, and the BIOS."""
from backend.harness import *
from romm_deck import saves as S
from romm_deck import api as A


async def run():
    # ---- RetroArch: flat files, uploaded one by one ----
    launch(1, play="save", save="1")
    calls = (FAKE / "calls.log").read_text()
    check(f"-L {HOME}/.var/app/org.libretro.RetroArch/config/retroarch/cores/mgba_libretro.so {ROMS}/gba/Pokemon Emerald (USA).gba" in calls, "RetroArch launched with mGBA core and the rom")
    names = sorted(a["file_name"] for k in ("saves", "states") for a in M.ASSETS[k] if a["rom_id"] == 1)
    check(names == ["Pokemon Emerald (USA).srm", "Pokemon Emerald (USA).state1"], f"srm + state uploaded as plain files: {names}")
    n = len(M.UPLOADS); launch(1, play="save", save="1"); check(len(M.UPLOADS) == n, "unchanged saves are not re-uploaded")
    launch(1, play="save", save="2"); check(len(M.UPLOADS) == n + 2, "changed saves uploaded again")

    # another device updates the save on RomM -> pulled before next launch
    srm = next(a for a in M.ASSETS["saves"] if a["rom_id"] == 1)
    srm.update(data=b"from-other-device\n", updated_at=M.tick())
    launch(1, play="none")
    check((RA / "saves/Pokemon Emerald (USA).srm").read_bytes() == b"from-other-device\n", "newer RomM save pulled before launch")
    n = len(M.UPLOADS); launch(1, play="none"); check(len(M.UPLOADS) == n, "a pulled save isn't bounced back up")

    # conflict: changed both here and on RomM; RomM copy is newer
    (RA / "saves/Pokemon Emerald (USA).srm").write_text("local-edit\n")
    os.utime(RA / "saves/Pokemon Emerald (USA).srm", (1, 1))  # local older
    srm.update(data=b"remote-edit\n", updated_at=M.tick())
    launch(1, play="none")
    conflicts = [a for a in M.ASSETS["saves"] if a["file_name"].startswith("conflict-")]
    check((RA / "saves/Pokemon Emerald (USA).srm").read_bytes() == b"remote-edit\n" and conflicts and conflicts[0]["data"] == b"local-edit\n",
          "conflict: newer RomM copy kept locally, local copy uploaded as conflict-…")
    # conflict where local is newer
    (RA / "saves/Pokemon Emerald (USA).srm").write_text("local-newer\n")
    srm.update(data=b"remote-older\n", updated_at="2020-01-01T00:00:00+00:00")
    launch(1, play="none")
    conflicts = [a["data"] for a in M.ASSETS["saves"] if a["file_name"].startswith("conflict-")]
    check((RA / "saves/Pokemon Emerald (USA).srm").read_text() == "local-newer\n" and srm["data"] == b"local-newer\n"
          and b"remote-older\n" in conflicts, "conflict: newer local copy kept and pushed; older RomM copy kept as conflict-…")
    # a save name RomM would rename (":") goes up zipped so it comes back with the exact name
    (RA / "saves/Zelda: Minish Cap.srm").write_text("x")
    check(not S._is_flat(["saves/Zelda: Minish Cap.srm"], "saves") and S._is_flat(["saves/Pokemon Emerald (USA).srm"], "saves")
          and not S._is_flat(["rom-folder/x.sav"], "saves"), "names with : and files outside the main folder are zipped")

    # ---- Dolphin: nested folders, one zip per game ----
    launch(3, play="save", save="a")
    check("dolphin 0 -b -e" in (FAKE / "calls.log").read_text(), "Dolphin launched with vblank_mode=0 and -b -e")
    z = next(a for a in M.ASSETS["saves"] if a["rom_id"] == 3)
    with zipfile.ZipFile(io.BytesIO(z["data"])) as zf:
        members = sorted(zf.namelist())
    check(z["file_name"] == "dolphin-saves.romm.zip" and members == ["GC/USA/Card A/01-GZLE-gczelda.gci", "Wii/00010000/475a4c45/data/banner.bin"],
          f"Dolphin saves zipped, Wii system files left out: {z['file_name']} {members}")
    st = next(a for a in M.ASSETS["states"] if a["rom_id"] == 3)
    check(st["file_name"] == "StateSaves/GZLE01.s01" or st["file_name"] == "GZLE01.s01", f"Dolphin state uploaded: {st['file_name']}")

    # fresh device: saves wiped locally and no sync history -> restored from RomM
    shutil.rmtree(DOL / "GC/USA"); shutil.rmtree(DOL / "Wii/title/00010000")
    (config.SETTINGS_DIR / "sync.json").unlink()
    r = await P.sync_saves(3)
    check(r["done"] == 1 and (DOL / "GC/USA/Card A/01-GZLE-gczelda.gci").read_text() == "gci-a\n"
          and (DOL / "Wii/title/00010000/475a4c45/data/banner.bin").exists(), f"fresh device: Dolphin saves restored from the zip ({r})")

    # ---- Ryubing flatpak (not linked by EmuDeck) ----
    launch(4, play="save", save="x")
    z = next((a for a in M.ASSETS["saves"] if a["rom_id"] == 4), None)
    members = sorted(zipfile.ZipFile(io.BytesIO(z["data"])).namelist()) if z else []
    check(z and z["emulator"] == "ryujinx" and "ryubing-save/0000000000000002/0/progress.dat" in members
          and "ryubing-saveMeta/0000000000000002/00000001.meta" in members, f"Ryubing flatpak saves uploaded: {members}")

    # ---- emulator ignoring EmuDeck's folder: found in its own folder ----
    launch(5, play="save", save="p")
    z = next((a for a in M.ASSETS["saves"] if a["rom_id"] == 5), None)
    members = zipfile.ZipFile(io.BytesIO(z["data"])).namelist() if z else []
    check(members == ["duckstation-memcards/Crash (USA)_1.mcd"], f"DuckStation card found in ~/.local/share/duckstation: {members}")

    # ---- melonDS saving next to the game ----
    launch(7, play="save", save="n")
    z = next((a for a in M.ASSETS["saves"] if a["rom_id"] == 7), None)
    members = zipfile.ZipFile(io.BytesIO(z["data"])).namelist() if z else []
    check(members == ["rom-folder/Pokemon Platinum (USA).sav"], f"melonDS save next to the rom found: {members}")
    (ROMS / "nds/Pokemon Platinum (USA).sav").unlink(); (config.SETTINGS_DIR / "sync.json").unlink()
    await P.sync_saves(7)
    check((ROMS / "nds/Pokemon Platinum (USA).sav").read_text() == "sav-n\n", "melonDS save restored next to the rom")

    # ---- a folder this machine doesn't have: restored into the main one ----
    z["data"] = zipped = (lambda b: (zipfile.ZipFile(b, "w").writestr("some-other-pc/x.sav", "other") or b))(io.BytesIO())
    z["data"] = zipped.getvalue(); z["updated_at"] = M.tick()
    await P.sync_saves(7)
    check((EMU / "saves/melonds/saves/x.sav").read_text() == "other", "unknown folder falls back to the emulator's main save folder")

    # ---- a save from RomM never replaces a game file or another game's save, nor claims it ----
    victim, victim_sav = ROMS / "nds/Victim.nds", ROMS / "nds/Victim.sav"
    victim.write_text("ROM"); victim_sav.write_text("victim save")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zz:
        zz.writestr("rom-folder/Victim.nds", "evil"); zz.writestr("rom-folder/Victim.sav", "evil")
        zz.writestr("rom-folder/Pokemon Platinum (USA).sav", "sav-from-romm\n")
    z["data"] = buf.getvalue(); z["updated_at"] = "2001-01-01T00:00:00Z"  # older than the files here: a "conflict"
    await P.sync_saves(7)
    owned = json.loads((config.SETTINGS_DIR / "sync.json").read_text())["7"]["files"]["saves"]
    check(victim.read_text() == "ROM" and victim_sav.read_text() == "victim save"
          and not any("Victim" in k for k in owned)
          and not any(b"victim save" in a["data"] or b"ROM" == a["data"] for a in M.ASSETS["saves"] if a["rom_id"] == 7),
          f"a save zip naming a game file or another game's save: neither written, claimed nor uploaded: {owned}")
    z["updated_at"] = M.tick()
    await P.sync_saves(7)
    check((ROMS / "nds/Pokemon Platinum (USA).sav").read_text() == "sav-from-romm\n" and victim.read_text() == "ROM",
          "...while the game's own save in the same zip is restored")
    victim.unlink(); victim_sav.unlink()

    # ---- saves from RomM don't fill the disk ----
    margin, A.DISK_MARGIN = A.DISK_MARGIN, 1 << 62
    z["data"] = (lambda b: (zipfile.ZipFile(b, "w").writestr("rom-folder/Pokemon Platinum (USA).sav", "too-big") or b))(io.BytesIO()).getvalue()
    z["updated_at"] = M.tick()
    r = await P.sync_saves(7)
    A.DISK_MARGIN = margin
    check(r["failed"] and "free space" in r["failed"][0] and (ROMS / "nds/Pokemon Platinum (USA).sav").read_text() == "sav-from-romm\n",
          f"a save download that wouldn't fit on the disk stops before writing: {r}")
    await P.sync_saves(7)

    # ---- the same folder linked twice is only watched once ----
    labels = [l for _, l, _ in S.roots(config.load("installed")["3"])]
    check("dolphin-gc" not in labels and labels[:3] == ["GC", "StateSaves", "Wii"], f"Dolphin folders not doubled: {labels}")

    # ---- BIOS ----
    r = await P.bios(4)
    check(r["ok"] and (EMU / "bios/prod.keys").exists() and (RYU_FP / "system/prod.keys").exists(), "Switch keys go to bios and Ryubing's system folder")
