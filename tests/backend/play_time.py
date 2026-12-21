"""Play time and the user's own data on a game (status, backlog, rating...), kept on this PC and sent to RomM."""
from backend.harness import *
from romm_deck import plays, session as SES


def clock_at(wall, asleep=0.0, boot="boot-a"):
    return {"wall": wall, "boot": boot, "asleep": asleep}


def play(rom_id, minutes, asleep_minutes=0):
    """A finished game session of `minutes` (of which `asleep_minutes` asleep), ending now, closed the usual way."""
    dead = subprocess.Popen(["true"]); dead.wait()
    SES.start(str(rom_id), config.load("installed")[str(rom_id)], None, [dead.pid])
    s = config.load(f"session-{rom_id}")
    now = plays.clock()
    s["clock"] = {**now, "wall": now["wall"] - minutes * 60, "asleep": now["asleep"] - asleep_minutes * 60}
    config.save(f"session-{rom_id}", s)
    return SES.finish()


async def run():
    # ---- counting a session ----
    t = 1_800_000_000.0
    check(plays.record("99", clock_at(t), clock_at(t + 600, asleep=300)) == 300,
          "time asleep doesn't count: 10 minutes with 5 asleep is 5 minutes played")
    check(plays.record("99", clock_at(t), clock_at(t + 30)) == 0, "a session under a minute isn't counted")
    check(plays.record("99", clock_at(t), clock_at(t + 600, boot="boot-b")) == 0,
          "a session across a restart isn't counted (when it ended isn't known)")
    check(plays.record("99", None, clock_at(t + 600)) == 0, "a session from before 0.6.0 (no start clock) isn't counted")
    check(plays.played()["99"]["seconds"] == 300 and plays.played()["99"]["sessions"] == 1, "…only the real one is added up here")
    q = config.load("plays-pending")["sessions"]
    check(len(q) == 1 and q[0]["ms"] == 300_000 and q[0]["end"] - q[0]["start"] == 600, f"and queued for RomM: {q}")
    with config.editing("plays-pending") as q:
        q.clear()

    # ---- a game closes: its play time goes to RomM with its saves ----
    if "1" not in config.load("installed"):
        await P.download(1); await wait_downloads()
    n = len(M.PLAY_SESSIONS)
    check(play(1, 25, asleep_minutes=5) == 1, "(a 25-minute session of Pokemon Emerald, 5 of them asleep, closes)")
    got = M.PLAY_SESSIONS[n:]
    check(len(got) == 1 and got[0]["rom_id"] == 1 and abs(got[0]["duration_ms"] - 20 * 60_000) < 5000
          and 24 * 60 <= (got[0]["end_time"] - got[0]["start_time"]).total_seconds() <= 26 * 60,
          f"RomM gets the session: 20 minutes played between start and end: {got}")
    check(plays.status()["waiting"] == 0 and not plays.status()["error"], "nothing left waiting")
    g = await P.game(1)
    check(g["progress"]["now_playing"] and g["progress"]["status"] == "incomplete" and g["progress"]["last_played"] > 0,
          f"the game page shows what RomM now says (playing, last played): {g['progress']}")
    check(g["played"]["seconds"] >= 20 * 60 - 5 and g["played"]["last"] > 0, f"…and the time played on this PC: {g['played']}")

    # RomM down: the session waits and goes with the next sync
    M.PLAYS_DOWN[0] = True
    n = len(M.PLAY_SESSIONS)
    play(1, 3)
    st = plays.status()
    check(st["waiting"] == 1 and "503" in st["error"] and len(M.PLAY_SESSIONS) == n, f"RomM down: the session waits: {st}")
    check((await P.options())["play_time"]["waiting"] == 1, "the panel can say one is waiting")
    M.PLAYS_DOWN[0] = False
    await P.sync_saves()
    check(len(M.PLAY_SESSIONS) == n + 1 and plays.status()["waiting"] == 0, "it goes with the next Sync all saves")
    # sending one RomM already has is harmless (RomM says duplicate)
    last = M.PLAY_SESSIONS[-1]
    with config.editing("plays-pending") as q:
        q["sessions"] = [{"rom_id": "1", "start": last["start_time"].timestamp(), "end": last["end_time"].timestamp(), "ms": 60_000}]
    check(plays.try_send() == 1 and len(M.PLAY_SESSIONS) == n + 1 and plays.status()["waiting"] == 0,
          "a session sent twice isn't counted twice by RomM")
    # a session RomM can't take at all (it answers 422) is dropped rather than blocking the rest forever
    with config.editing("plays-pending") as q:
        q["sessions"] = [{"rom_id": "1", "start": t + 60, "end": t, "ms": 60_000}]
    plays.try_send()
    check(plays.status()["waiting"] == 0, "a session RomM refuses as invalid is dropped, not retried forever")

    # the token is missing roms.user.write
    M.USER_WRITE[0] = False
    play(1, 2)
    st = plays.status()
    check(st["waiting"] == 1 and "roms.user.write" in st["error"], f"a token without roms.user.write: kept, and why: {st}")
    r = await P.set_progress(1, "status", "finished")
    check(not r["ok"] and "roms.user.write" in r["error"], f"…and changing a status says what's missing: {r}")
    M.USER_WRITE[0] = True
    plays.try_send()
    check(plays.status()["waiting"] == 0, "once it's allowed, the waiting session goes")

    # turned off: kept on this PC only, and nothing waiting is sent
    await P.set_option("send_play_time", False)
    n = len(M.PLAY_SESSIONS); before = plays.played()["1"]["seconds"]
    play(1, 4)
    check(len(M.PLAY_SESSIONS) == n and plays.status()["waiting"] == 0 and plays.played()["1"]["seconds"] > before,
          "Send play time off: counted on this PC, nothing sent or queued")
    check((await P.options())["send_play_time"] is False, "(the switch shows off)")
    await P.set_option("send_play_time", "yes")
    check((await P.options())["send_play_time"] is False, "only true or false turn it on or off")
    await P.set_option("send_play_time", True)

    # ---- the user's own data on a game ----
    r = await P.set_progress(1, "status", "finished")
    check(r["ok"] and r["progress"]["status"] == "finished" and M.ROM_USER[1]["status"] == "finished", f"status set on RomM: {r}")
    r = await P.set_progress(1, "status", None)
    check(r["ok"] and M.ROM_USER[1]["status"] is None, "status cleared")
    for field, value in (("backlogged", True), ("now_playing", False), ("rating", 8), ("completion", 70)):
        r = await P.set_progress(1, field, value)
        check(r["ok"] and M.ROM_USER[1][field] == value and r["progress"][field] == value, f"{field} = {value}")
    for field, value in (("rating", 11), ("completion", -1), ("status", "beaten"), ("hidden", True), ("rating", True),
                         ("backlogged", "yes")):
        r = await P.set_progress(1, field, value)
        check(not r["ok"], f"refused: {field} = {value!r}")
    g = await P.game(1)
    check(g["progress"] == {**g["progress"], "backlogged": True, "now_playing": False, "rating": 8, "completion": 70},
          f"the game page reads it back: {g['progress']}")
    g = await P.game(52)
    check(g["progress"]["status"] is None and g["played"] is None, "a game never played: nothing set")

    # ---- a game RomM moved keeps its play time ----
    plays.move("99", "98")
    check("99" not in plays.played() and plays.played()["98"]["seconds"] == 300, "play time follows a game RomM moved")
