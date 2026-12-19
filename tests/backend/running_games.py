"""A game while it runs: Steam's Exit game, popups, and games that can't be removed yet."""
from backend.harness import *
import signal
from romm_deck import session as SES


async def run():
    # ---- closing a game with Steam's "Exit game" (it signals the game's whole process tree) ----
    if "1" not in config.load("installed"):  # (removed by an earlier test)
        await P.download(1); await wait_downloads()
    def start_game(save):
        (FAKE / "playing").unlink(missing_ok=True)
        env = {**os.environ, "PLAY": "hold", "SAVE": save}
        proc = subprocess.Popen([sys.executable, str(PLUG / "bin/romm_launch.py"), "1"], env=env, start_new_session=True)
        for _ in range(200):
            if (FAKE / "playing").exists() and SES.pending():
                break
            time.sleep(0.05)
        return proc
    srm = RA / "saves/Pokemon Emerald (USA).srm"

    await popups()
    n = len(M.UPLOADS); proc = start_game("exit1")
    check(SES.finish() == 0 and SES.pending(), "while the game runs, nothing finishes it early")
    os.killpg(proc.pid, signal.SIGTERM)  # Steam: "Exit game"
    rc = proc.wait(timeout=30)
    check(len(M.UPLOADS) > n and not SES.pending(), f"Exit game: the emulator closes, the launcher still pushes the save ({len(M.UPLOADS) - n} up)")
    check(srm.read_text().strip() == "srm-exit1" and any(u[3].endswith(".srm") for u in M.UPLOADS[n:]),
          "…and it's the save from this session")
    got = await popups()
    check([t for t, _ in got] == ["Saves synced", "Saves synced"] and "Pokemon Emerald" in got[0][1]
          and "pushed 1 save file to RomM" in got[1][1], f"popups when the game starts and after it closes: {got}")

    n = len(M.UPLOADS); proc = start_game("exit2")
    os.killpg(proc.pid, signal.SIGKILL)  # Steam gives up waiting and kills everything, launcher included
    proc.wait(timeout=30)
    check(len(M.UPLOADS) == n and SES.pending(), "(launcher killed before it could push: the session is still waiting)")
    await P.game_closed(4000001)  # the panel hears from Steam that the game stopped
    check(len(M.UPLOADS) > n and not SES.pending(), "the plugin pushes the save when Steam reports the game stopped")
    got = await popups()
    check(len(got) == 2 and "pushed 1 save file" in got[1][1], f"…with the same popup: {got}")

    n = len(M.UPLOADS); proc = start_game("exit3")
    os.killpg(proc.pid, signal.SIGKILL); proc.wait(timeout=30)
    await P._main()  # power-off / Decky restart: the plugin finishes it when it starts
    for _ in range(100):
        if not SES.pending():
            break
        await asyncio.sleep(0.05)
    check(len(M.UPLOADS) > n and not SES.pending(), "a game left unfinished (crash, power-off) is finished when the plugin starts")
    await popups()
    n = len(M.UPLOADS); launch(1, play="none")
    check(len(M.UPLOADS) == n and not SES.pending(), "a normal launch after that: nothing re-uploaded, nothing left over")
    got = await popups()
    check(got == [("Saves synced", "Pokemon Emerald: already up to date with RomM"),
                  ("Saves synced", "Pokemon Emerald: RomM already has your latest saves")], f"nothing to sync still says so: {got}")
    # RomM down: the popups say so
    real_url = config.load("settings")["url"]; st = config.load("settings"); st["url"] = "http://127.0.0.1:9"; config.save("settings", st)
    launch(1, play="save", save="offline")
    got = await popups()
    check([t for t, _ in got] == ["Saves not synced", "Saves not pushed"] and "safe on this PC" in got[1][1], f"RomM unreachable: {got}")
    st["url"] = real_url; config.save("settings", st)
    # the controller preset says when it goes on and off
    (DMI / "sys_vendor").write_text("ASUSTeK COMPUTER INC.\n"); (DMI / "product_name").write_text("ROG Ally X RC72LA\n")
    await P.set_preset("switch", True)
    launch(70)
    got = await popups()
    titles = [t for t, _ in got]
    check("Controller preset on" in titles and "Controller preset off" in titles
          and titles.index("Controller preset on") < titles.index("Controller preset off")
          and any(t == "Controller preset on" and b.endswith("reading the Ally's motion") for t, b in got),
          f"controller preset popups at start and stop: {got}")
    await P.set_preset("switch", False)
    launch(70)
    got = await popups()
    check(not any(t.startswith("Controller") for t, _ in got), f"preset off: no controller popups: {got}")
    # popups left from while the plugin wasn't running aren't shown later
    config.notify("Old", "x"); old = sorted((config.SETTINGS_DIR / "notify").glob("*.json"))[-1]
    os.utime(old, (1, 1))
    check(await popups() == [] and not old.exists(), "stale popups are dropped, not shown late")
    # a game that's running can't be removed (single or several at once)
    playing = subprocess.Popen(["sleep", "30"])
    SES.start("1", config.load("installed")["1"], {}, [playing.pid])
    r = await P.uninstall(1)
    check(not r["ok"] and "running" in r["error"] and "1" in config.load("installed"), f"removing a game while it runs is refused: {r.get('error')}")
    playing.kill(); playing.wait()
    check(SES.finish() == 1, "(game closed)")
    await popups()
    # after a reboot, a different program may have the old launcher's process number: not "still running"
    other = subprocess.Popen(["sleep", "30"])
    g1 = config.load("installed")["1"]
    SES.start("1", g1, SES_before := {}, [other.pid])
    check(SES.finish() == 0, "(the game's process is still running: wait)")
    s1 = config.load("session-1"); s1["pids"][0][1] -= 1; config.save("session-1", s1)  # same number, different process
    check(SES.finish() == 1 and not SES.pending(), "a reused process number after a reboot doesn't block the session forever")
    other.kill(); other.wait(); await popups()
