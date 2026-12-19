"""Steam game pages, the panel's look, Sync all, and games already on the PC."""
from backend.harness import *
from romm_deck import saves as S
from romm_deck import api as A


async def run():
    # ---- RomM's details for Steam game pages ----
    rich = {  # shaped like RomM 5.4.1's /api/roms/{id}
        "id": 1, "summary": "Catch Pokémon in Hoenn.", "platform_display_name": "GBA",
        "fs_name": "Pokemon Emerald (USA).gba", "fs_size_bytes": 16 * 1024 * 1024, "regions": ["USA"], "languages": ["En"],
        "tags": ["Rev 1"], "revision": "1", "alternative_names": ["Pocket Monsters Emerald"],
        "metadatum": {"genres": ["RPG", "Adventure"], "franchises": ["Pokémon"], "collections": ["Pokémon Gen III"],
                      "companies": ["Game Freak", "Nintendo"], "developers": ["Game Freak"], "publishers": ["Nintendo"],
                      "game_modes": ["Single player", "Multiplayer"], "age_ratings": ["E"], "player_count": "1-4",
                      "first_release_date": 1095724800000, "average_rating": 85.4, "rating_count": 1234},
        "igdb_metadata": {"themes": ["Fantasy"], "player_perspectives": ["Bird view / Isometric"], "keywords": ["pokemon", "monsters"]},
        "hltb_metadata": {"main_story": 120600, "main_plus_extra": 165600, "completionist": 543600},
        "merged_ra_metadata": {"achievements": [{"points": 10, "badge_id": "b1", "title": "First Badge", "description": "Win at Rustboro", "badge_url": "https://media.retroachievements.org/Badge/b1.png"},
                                                {"points": 25, "badge_id": "b2", "title": "Champion"}, {"points": 5, "badge_id": "b3"}]},
        "rom_user": {"status": "now_playing", "completion": 40, "rating": 9, "now_playing": True, "backlogged": False, "last_played": "2026-10-20T18:30:00.123456Z"},
        "ra_id": 515, "hltb_id": 77, "youtube_video_id": "a b",
        "merged_screenshots": ["/assets/romm/resources/roms/1/screenshots/0.jpg", "/assets/romm/resources/roms/1/screenshots/1.png"],
        "all_user_notes": [{"title": "Where I am", "content": "Before Sootopolis.\nNeed HM07.", "updated_at": "2026-10-01T10:00:00+00:00", "username": "me"},
                           {"title": "", "content": "x" * 1500, "created_at": "2026-09-01T10:00:00", "username": "friend"}],
        "user_saves": [{"file_name": "Pokemon Emerald (USA).srm", "emulator": "mgba", "updated_at": "2026-10-20T19:00:00Z"}],
        "user_states": [{"file_name": "Pokemon Emerald (USA).state1", "emulator": "mgba", "updated_at": "2026-10-19T19:00:00Z"}],
    }
    d = metadata.details(rich)
    facts = dict(d["facts"])
    check(d["description"] == "Catch Pokémon in Hoenn." and d["developers"] == ["Game Freak"] and d["publishers"] == ["Nintendo"]
          and d["release_date"] == 1095724800 and d["rating"] == 85 and d["features"] == [1, 2],
          f"Steam's own fields from RomM: developer, publisher, date (ms -> s), rating, feature icons: {[d[k] for k in ('developers', 'publishers', 'release_date', 'rating', 'features')]}")
    check(facts.get("Genres") == "RPG, Adventure" and facts.get("Players") == "1-4" and facts.get("Franchise") == "Pokémon"
          and facts.get("Rating") == "85/100 (1,234 ratings)" and facts.get("How long to beat") == "Main 34 h · Main + extras 46 h · Completionist 151 h"
          and facts.get("RetroAchievements") == "3 achievements, 40 points" and facts.get("File") == "Pokemon Emerald (USA).gba · 16 MB"
          and facts.get("In your RomM") == "Now playing, 40% complete, rated 9/10, now playing" and facts.get("RomM game") == "#1",
          f"every other RomM fact as a row ({len(facts)}): {list(facts)}")
    check(metadata.details({"summary": None, "igdb_metadata": {"companies": [{"name": "Retro Studios"}], "first_release_date": 1631836800, "total_rating": "8.9"}})
          | {"facts": []} == {"description": "", "developers": ["Retro Studios"], "publishers": [], "release_date": 1631836800, "rating": 89, "features": [], "facts": [],
                              "links": [], "activity": []},
          "IGDB's fields when RomM's own are missing (and a 0-10 score scaled to 100)")
    check(metadata.details({}) == {"description": "", "developers": [], "publishers": [], "release_date": None, "rating": None, "features": [], "facts": [],
                                  "links": [], "activity": []},
          "a game with no metadata: nothing, no error")
    # the Game Info buttons and the Activity list
    check(metadata.links(rich, "http://romm.lan:8080/") == [["RomM", "http://romm.lan:8080/rom/1"], ["RetroAchievements", "https://retroachievements.org/game/515"],
                                                         ["HowLongToBeat", "https://howlongtobeat.com/game/77"], ["Trailer", "https://www.youtube.com/watch?v=a%20b"]],
          f"Game Info buttons: the game in RomM, plus the sites RomM matched it to: {metadata.links(rich, 'http://romm.lan:8080/')}")
    progress = {"total": 2, "results": [
        {"rom_ra_id": 999, "earned_achievements": [{"id": "b1", "date": "2026-01-01 00:00:00"}]},  # another game's
        {"rom_ra_id": 515, "num_awarded": 2, "max_possible": 3, "highest_award_kind": "beaten-hardcore", "most_recent_awarded_date": "2026-10-10 12:00:00",
         "earned_achievements": [{"id": "b1", "date": "2026-10-02 08:00:00"}, {"id": "b2", "date": "2026-10-10 12:00:00", "date_hardcore": "2026-10-10 12:00:00"}]}]}
    acts = metadata.activity(rich, progress)
    kinds = [a["kind"] for a in acts]
    check(kinds == ["save", "played", "state", "achievement", "award", "achievement", "note", "note"],
          f"Activity, newest first: saves, states, last played, achievements, notes: {kinds}")
    first = next(a for a in acts if a["title"] == "First Badge")
    check(first["at"] == 1790928000 and first["body"] == "Win at Rustboro · 10 points" and first["image"].endswith("b1.png"),
          f"an unlock: its title, description, points and badge, at its time (UTC): {first}")
    champ = next(a for a in acts if a["title"] == "Champion")
    check(champ["body"] == "25 points · hardcore", f"hardcore unlocks say so: {champ['body']!r}")
    check(not any(a["at"] == metadata._when("2026-01-01 00:00:00") for a in acts), "another game's unlocks aren't listed")
    note = next(a for a in acts if a["title"] == "Where I am")
    long_note = next(a for a in acts if a["kind"] == "note" and a["by"] == "friend")
    check(note["body"] == "Before Sootopolis.\nNeed HM07." and note["by"] == "me" and long_note["title"] == "Note" and len(long_note["body"]) == 1201,
          "notes: title, text (long ones shortened), and who wrote them")
    check(metadata._when("2026-10-20T18:30:00.123456Z") == metadata._when("2026-10-20 18:30:00") == 1792521000 and metadata._when(1792521000000) == 1792521000
          and metadata._when("nonsense") is None and metadata._when(None) is None, "RomM's and RetroAchievements' times understood (and nonsense ignored)")
    check(metadata.activity(rich)[0]["kind"] == "save" and not any(a["kind"] == "achievement" for a in metadata.activity(rich)),
          "no RetroAchievements progress (not linked, or no permission): the rest still shows")
    M.ROMS[1].update(rich)
    events[:] = [e for e in events if e[0] != "steam_details"]
    first = await P.steam_details()
    for _ in range(100):
        if any(e[0] == "steam_details" for e in events):
            break
        await asyncio.sleep(0.05)
    sent = next((e[1] for e in events if e[0] == "steam_details"), {})
    check(first == {} and sent.get("4000001", {}).get("developers") == ["Game Freak"] and len(sent["4000001"]["facts"]) >= 15,
          "Steam page details: fetched from RomM in the background, then sent to Steam")
    shots = sent["4000001"].get("screenshots") or []
    check(shots == [f"shots/1/{hashlib.sha1(p.encode()).hexdigest()[:12]}{p[-4:]}" for p in rich["merged_screenshots"]]
          and all((config.DATA_DIR / s).read_bytes() == b"\x89PNG fake" for s in shots),
          f"RomM's screenshots copied to the folder Decky serves to Steam's pages: {shots}")
    check(sent["4000001"]["links"][0] == ["RomM", URL.rstrip("/") + "/rom/1"] and any(a["kind"] == "note" for a in sent["4000001"]["activity"]),
          "…plus the RomM link and the Activity list")

    async def next_details():
        events[:] = [e for e in events if e[0] != "steam_details"]
        for _ in range(100):
            if any(e[0] == "steam_details" for e in events):
                return next(e[1] for e in events if e[0] == "steam_details")
            await asyncio.sleep(0.05)
        return None
    M.ME["ra_progression"] = progress
    await P.page_opened(4000001)
    check(await next_details() is None, "page opened again soon: nothing asked of RomM (it caught up minutes ago)")
    kept = config.load("steam-details"); kept["1"]["at"] -= 20 * 60; config.save("steam-details", kept)
    await P.page_opened(4000001)
    got = await next_details()
    check(got and [a["title"] for a in got["4000001"]["activity"] if a["kind"] == "achievement"] == ["Champion", "First Badge"],
          "page opened 20 minutes later: catches up, with your RetroAchievements unlocks (from RomM's /users/me)")
    await P.page_opened(123456)
    check(await next_details() is None, "another app's page: nothing")
    M.ROMS[1]["user_saves"] = [{"file_name": "Pokemon Emerald (USA).srm", "emulator": "mgba", "updated_at": "2026-10-25T09:00:00Z"}]
    await P.game_closed(4000001)
    got = await next_details()
    check(got and any(a["kind"] == "save" and a["at"] == metadata._when("2026-10-25T09:00:00Z") for a in got["4000001"]["activity"]), "a game closed: its page catches up (the save it just pushed)")
    S._mark(1, False, "Couldn't reach RomM")
    top = (await P.steam_details())["4000001"]["activity"][0]
    check(top["kind"] == "sync-failed" and top["body"] == "Couldn't reach RomM", f"the last save sync on this PC is in Activity too: {top}")
    S._mark(1, True)
    M.ME["ra_progression"] = None
    kept = config.load("steam-details")
    check("1" in kept and (await P.steam_details())["4000001"]["rating"] == 85, "…kept on the PC, so they're there straight away next time")
    events[:] = []
    kept["1"]["at"] -= 8 * 86400; config.save("steam-details", kept)
    await P.steam_details()
    for _ in range(100):
        if any(e[0] == "steam_details" for e in events):
            break
        await asyncio.sleep(0.05)
    check(config.load("steam-details")["1"]["at"] > time.time() - 60, "…and refreshed from RomM once they're a week old")
    with_cards = {str(g["app_id"]) for g in library.installed().values() if g.get("app_id")}
    check(set(await P.steam_details()) <= with_cards, "only games with a Steam card")
    check((await P.options())["steam_pages"] is True, "on by default")
    await P.set_option("steam_pages", False); check((await P.options())["steam_pages"] is False, "the off switch is remembered")
    await P.set_option("steam_pages", True)
    g1 = await P.game(1)
    check(g1["about"] == {"developers": ["Game Freak"], "release_date": 1095724800} and "description" not in g1["about"],
          "the plugin's own game page: just developer and year, no description")

    # ---- the panel's look: covers, counts, save status ----
    listed = {r["id"]: r for r in await P.roms("collection", 10)}
    t = await P.thumb(1, listed[1]["cover"])
    url = t["data"]
    covers = config.SETTINGS_DIR / "covers"
    check(url.startswith("data:image/png;base64,") and len(list(covers.glob("1-*"))) == 1, f"a game's cover for the panel, saved on the PC: {url[:40]}…")
    check(t["url"] == URL + listed[1]["cover"], f"…plus RomM's own address for it, in case Steam won't show the saved copy: {t['url']}")
    good = config.load("settings"); config.save("settings", {**good, "url": "http://127.0.0.1:9"})
    check((await P.thumb(1, listed[1]["cover"]))["data"] == url and (await P.thumb(1, ""))["data"] == url,
          "…shown again without asking RomM (also from the On this PC list, which has no cover path)")
    t3 = await P.thumb(3, listed[3]["cover"])
    check(t3["data"] == "" and t3["url"].endswith(listed[3]["cover"]), f"RomM unreachable and no saved cover: no error, RomM's address to try: {t3}")
    check(await P.thumb(3, "") == {"data": "", "url": ""}, "…and with no path known either: nothing (the placeholder shows)")
    check(any("No cover for rom 3" in r.getMessage() for r in log_records), "a cover that couldn't be fetched is logged, with the reason")
    config.save("settings", good)
    M.ROMS[1]["path_cover_large"] = "/assets/romm/resources/roms/1/cover/big.png?ts=2"  # changed in RomM
    url2 = (await P.thumb(1, M.ROMS[1]["path_cover_large"]))["data"]
    check(url2.startswith("data:image/") and len(list(covers.glob("1-*"))) == 1, "a cover changed in RomM replaces the saved one")
    M.ROMS[6]["path_cover_large"] = None
    check(await P.thumb(6, "") == {"data": "", "url": ""}, "a game with no cover in RomM: none")
    s_ = await P.summary()
    check(s_["on_pc"] == len(library.installed()) and s_["platforms"] >= 1 and "collections" in s_, f"home page counts: {s_}")
    g1 = await P.game(1)
    check(g1["syncs"] and g1["saves"] and g1["saves"]["ok"] and time.time() - g1["saves"]["at"] < 600, f"game page: when its saves last synced ({g1['saves']})")
    g6 = await P.game(6)
    check(not g6["syncs"] and g6["saves"] is None, "a game whose saves aren't synced has no save status line")

    # ---- sync all + remove ----
    r = await P.sync_saves(); check(not r["failed"], f"sync all: {r}")
    installed = await P.installed(); check([g["id"] for g in installed] == [5, 2, 1, 7, 6, 3, 4], f"installed list: {[g['name'] for g in installed]}")

    config.save("settings", {"url": "http://127.0.0.1:9", "token": "rmm_x"})
    before = (FAKE / "calls.log").read_text().count("dolphin")
    rc = launch(3, play="save", save="b")
    check(rc == 0 and (FAKE / "calls.log").read_text().count("dolphin") == before + 1, "RomM unreachable: game still launches")
    log = (HOME / "homebrew/logs/romm-deck/launch.log").read_text()
    check("Can't reach RomM" in log, "launcher logs the failed sync to launch.log")
    st3 = config.load("sync-status").get("3", {})
    check(st3.get("ok") is False and "reach" in st3.get("error", "").lower(), f"…and the game page will say the last sync failed: {st3}")
    # ---- games put on the PC before the plugin ----
    await P.connect(URL, M.TOKEN)
    (ROMS / "gba/Metroid Fusion (USA).gba").write_bytes(b"x")
    (ROMS / "psx/Spyro (USA).chd").write_bytes(b"x")  # converted from .cue
    plats = await P.platforms()
    check([p["name"] for p in plats] == ["GBA", "NDS", "NGC", "PICO", "PSX", "SWITCH"], f"platforms listed: {[p['name'] for p in plats]}")
    gba = await P.roms("platform", 1)
    check({r["name"]: r["installed"] for r in gba} == {"Pokemon Emerald": True, "Metroid Fusion": True, "Not On PC": False},
          f"browsing a platform marks games already on the PC: {gba}")
    hits = await P.roms("search", "spyro")
    check(len(hits) == 1 and hits[0]["installed"], f"search works and finds the converted .chd copy: {hits}")
    old_page, old_max = A.RomM.ROMS_PAGE, M.PAGE_MAX
    A.RomM.ROMS_PAGE = M.PAGE_MAX = 2  # RomM 422s a limit over its cap: lists must come in pages
    try:
        paged = await P.roms("platform", 1)
    finally:
        A.RomM.ROMS_PAGE, M.PAGE_MAX = old_page, old_max
    check(sorted(r["name"] for r in paged) == sorted(r["name"] for r in gba), f"a platform bigger than one page is fetched page by page: {paged}")
    g = await P.game(51)
    check(g["installed"] and g["playable"] and not g["app_id"], "existing game can get a RomM Deck card")
    check(config.load("installed")["51"]["launch"].endswith("psx/Spyro (USA).chd"), "existing game launches its own file")
    games = config.load("installed"); del games["50"], games["51"]; config.save("installed", games)
    r = await P.scan()
    check(r["found"] == 2, f"scan finds games already on the PC: {r}")
