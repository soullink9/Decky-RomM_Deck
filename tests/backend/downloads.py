"""Pairing with RomM, downloading games, and their Steam cards."""
from backend.harness import *
import romm_deck


async def run():
    version = json.loads((SRC / "package.json").read_text())["version"]
    check(romm_deck.__version__ == version, f"one version everywhere: backend {romm_deck.__version__}, package.json {version}")
    await P._main()
    check(config.SETTINGS_DIR == HOME / "homebrew/settings/romm-deck", f"settings dir resolved from plugin location ({config.SETTINGS_DIR})")
    r = await P.connect(URL, "WRONG-CODE"); check(not r["ok"] and "Invalid" in r["error"], f"bad pairing code rejected: {r}")
    r = await P.connect(URL, "abcd-1234"); check(r["ok"], "pairing code exchanged for token")
    check(r.get("version") == "5.5.2" and "warning" not in r, f"a tested RomM version: no warning ({r})")
    from romm_deck import api
    for version, says in (("4.8.1", "older"), ("6.0.0", "newer"), ("5.6.0-beta.1", "newer")):
        M.VERSION[0] = version
        r = await P.connect(URL, "abcd-1234")
        check(r["ok"] and says in r.get("warning", "") and version in r["warning"],
              f"RomM {version}: still connects, with a warning that it's {says} than tested ({r.get('warning')})")
    for version in ("development", "", "5.4.1"):
        check(api.version_warning(version) == "", f"no warning for RomM version {version!r}")
    M.VERSION[0] = "5.5.2"
    check((await P.status())["connected"], "status connected")
    cols = await P.collections(); check([c["name"] for c in cols] == ["Favorites", "Recently added"], f"collections: {cols}")
    roms = await P.roms("collection", 10); check(len(roms) == 7 and not roms[0]["installed"], "collection roms listed")

    for rid in (1, 2, 3, 4, 5, 6, 7):
        await P.download(rid, "Pokemon Emerald" if rid == 1 else "")
    listed = await P.downloads()
    check(any(d["id"] == 1 and d["name"] == "Pokemon Emerald" for d in listed) and any(d["name"] == "RomM game #2" for d in listed),
          f"the home page can list what's downloading, with names: {[d['name'] for d in listed][:3]}")
    await wait_downloads()
    check(await P.downloads() == [], "…and nothing once they're done")
    done = {e[1]: e[2] for e in events if e[0] == "downloaded"}
    check(all(done[i]["ok"] for i in (1, 2, 3, 4, 5, 6, 7)), f"all downloads ok: {done}")
    check(any(e[0] == "progress" and e[2] == 100 for e in events), "progress reached 100%")
    games = config.load("installed")
    ROMS = EMU / "roms"
    check((ROMS / "gba/Pokemon Emerald (USA).gba").read_bytes() == M.CONTENT[1], "GBA rom in roms/gba")
    check(games["2"]["launch"].endswith("psx/Final Fantasy VII (USA)/Final Fantasy VII (USA).m3u"), f"multi-disc launches the m3u: {games['2']['launch']}")
    check(games["5"]["launch"].endswith("psx/Crash (USA)/Crash (USA).cue") and not (ROMS / "psx/Crash (USA).zip").exists(), "zipped PSX game unpacked, launches the .cue")
    check(games["3"]["launch"].endswith("gc/Wind Waker (USA).rvz"), "GameCube rom in roms/gc")
    check(games["6"]["launch"] is None and (ROMS / "pico8/game.p8").exists() and not done[6]["playable"], "unknown platform: downloaded to roms/<fs_slug>, no card")
    check(not list(ROMS.rglob("*.part")), "no partial files left")

    card = await P.card(1)
    check(card["exe"] == "/usr/bin/python3" and card["options"] == f'"{PLUG}/bin/romm_launch.py" 1', f"card points at the launcher: {card}")
    check(await P.card(6) is None, "no card for download-only platform")
    check(card["collections"] == ["Nintendo Game Boy Advance"] and (await P.card(4))["collections"] == ["Nintendo Switch", "Nintendo Switch - Ryujinx"],
          "cards carry EmuDeck-style collection names")
    await P.set_app_id(1, 4000001); check((await P.game(1))["app_id"] == 4000001, "app id stored")
    cov = await P.cover(1); check(cov and cov["ext"] == "png", "cover art fetched")
