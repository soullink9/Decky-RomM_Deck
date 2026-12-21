"""A game's page when RomM can't be reached: games on this PC still open, from what's kept here."""
from backend.harness import *


async def run():
    online = await P.game(1)
    check(online["offline"] == "" and online["running"] is False, "RomM answers: the page isn't marked offline")

    good = config.load("settings")
    config.save("settings", {**good, "url": "http://127.0.0.1:9"})  # nothing listens there
    try:
        g = await P.game(1)
        check("error" not in g and g["offline"], f"RomM off: a game on this PC still opens, and says why it's limited: {g.get('offline')}")
        check(set(g) == set(online), f"…with every field the page uses: {set(g) ^ set(online)}")
        same = ("id", "name", "platform", "platform_id", "installed", "playable", "app_id", "preset", "syncs", "saves", "played")
        check(all(g[k] == online[k] for k in same), f"…and what's kept here is the same as online: { {k: g[k] for k in same if g[k] != online[k]} }")
        r = await P.game(52)
        check("error" in r, f"RomM off: a game that isn't on this PC can't be shown: {r}")
    finally:
        config.save("settings", good)
    check((await P.game(1))["offline"] == "", "RomM back: the full page again")

    # its RomM entry is gone and nothing else matches: the game can still be played, so its page still opens
    gone = M.ROMS.pop(1)
    try:
        g = await P.game(1)
        check(g.get("installed") and "no longer has this game" in g["offline"], f"deleted from RomM: still opens, and says so: {g.get('offline')}")
    finally:
        M.ROMS[1] = gone
