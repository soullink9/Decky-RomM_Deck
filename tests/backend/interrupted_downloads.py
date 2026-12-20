"""Downloads that get cut off (continuing where they stopped) and downloads that are cancelled."""
from backend.harness import *
from romm_deck import api


async def run():
    # A game RomM keeps as one file, big enough to cut off part way
    M.ROMS[60] = M.rom(60, "Golden Sun", "gba", "gba", "Golden Sun (USA).gba", "gba", size=300_000)
    M.CONTENT[60] = bytes(range(256)) * 1172  # 300,032 bytes
    M.ROMS[60]["fs_size_bytes"] = len(M.CONTENT[60])
    waits = api.RomM.RETRY_WAITS
    api.RomM.RETRY_WAITS = (0, 0, 0)  # (no waiting between tries in the test)
    gba = ROMS / "gba"

    # cut off once: the download tries again by itself and asks only for the rest
    M.CUT[60] = [100_000]
    M.RANGES.clear()
    events.clear()
    await P.download(60, "Golden Sun"); await wait_downloads()
    done = [e[2] for e in events if e[0] == "downloaded" and e[1] == 60]
    check(done and done[-1]["ok"], f"a download cut off once finishes by itself: {done}")
    check((gba / "Golden Sun (USA).gba").read_bytes() == M.CONTENT[60], "…and the file is exactly RomM's")
    asked = [r for r in M.RANGES if r[0] == 60]
    check(len(asked) == 2 and asked[0][1] is None and asked[1][1] == "bytes=100000-" and asked[1][2],
          f"…the second try asks only for the rest, and only if the file is unchanged (If-Range): {asked}")
    check(not list(gba.glob(".romm-60*")) and not config.load("partials"), "…and leaves no partial file or note behind")

    # cut off on every try: the partial file is kept, and the next Download continues from it
    (gba / "Golden Sun (USA).gba").unlink(missing_ok=True)
    with config.editing("installed") as games:
        games.pop("60", None)
    M.CUT[60] = [50_000, 0, 0, 0]
    M.RANGES.clear()
    events.clear()
    await P.download(60, "Golden Sun"); await wait_downloads()
    done = [e[2] for e in events if e[0] == "downloaded" and e[1] == 60][-1]
    check(not done["ok"] and "cut off" in done["error"] and "continue" in done["error"],
          f"cut off on every try: says so, and that Download continues: {done['error']}")
    part = gba / ".romm-60.part"
    check(part.exists() and part.stat().st_size == 50_000 and str(part) in config.load("partials"),
          "…the 50,000 bytes that arrived are kept for next time")
    page = await P.game(60)
    check(page["partial_bytes"] == 50_000 and not page["installed"], f"…and the game page knows: {page['partial_bytes']} bytes")
    M.CUT.pop(60, None)
    M.RANGES.clear()
    await P.download(60, "Golden Sun"); await wait_downloads()
    check((gba / "Golden Sun (USA).gba").read_bytes() == M.CONTENT[60] and M.RANGES[0][1] == "bytes=50000-",
          f"Download again continues from byte 50,000 and the file is whole: {M.RANGES[:1]}")
    check(not part.exists() and (await P.game(60))["partial_bytes"] == 0, "…no partial file left")

    # RomM's file changed since the partial download: If-Range doesn't match, so the whole new file comes
    (gba / "Golden Sun (USA).gba").unlink()
    with config.editing("installed") as games:
        games.pop("60", None)
    M.CUT[60] = [70_000, 0, 0, 0]
    await P.download(60); await wait_downloads()
    M.CONTENT[60] = b"NEW" * 100_000
    M.CUT.pop(60, None)
    await P.download(60); await wait_downloads()
    check((gba / "Golden Sun (USA).gba").read_bytes() == M.CONTENT[60],
          "a partial download of a file RomM has since replaced isn't glued onto the new one")

    # the partial file can be thrown away from the game page
    (gba / "Golden Sun (USA).gba").unlink()
    with config.editing("installed") as games:
        games.pop("60", None)
    M.CUT[60] = [10_000, 0, 0, 0]
    await P.download(60); await wait_downloads()
    check(part.exists(), "(another partial download)")
    await P.discard_partial(60)
    check(not part.exists() and not config.load("partials"), "Delete the unfinished download removes the file and its note")
    M.CUT.pop(60, None)

    # a multi-file game (a zip RomM builds as it sends it) never continues: it starts over
    c = api.RomM(URL, M.TOKEN)
    multi_part = FAKE / "multi.part"
    multi_part.write_bytes(b"old")
    c.download("/api/roms/2/content/Final%20Fantasy%20VII%20(USA)", multi_part)
    check(multi_part.read_bytes() == M.CONTENT[2], "a download that can't continue starts from nothing")

    # Cancel: the download stops and nothing is left
    M.SLOW[60] = 0.01  # ~75 pieces of 4 KB: under a second, plenty of time to cancel
    events.clear()
    await P.download(60, "Golden Sun")
    for _ in range(100):
        if P.downloading.get(60):
            break
        await asyncio.sleep(0.02)
    check(await P.cancel_download(60), "Cancel reaches a running download")
    await wait_downloads()
    done = [e[2] for e in events if e[0] == "downloaded" and e[1] == 60]
    check(done and done[-1].get("cancelled") and not done[-1]["ok"], f"…which ends as cancelled: {done}")
    check(not (gba / "Golden Sun (USA).gba").exists() and not part.exists() and not config.load("partials"),
          "…leaving no game, partial file or note")
    check(not await P.cancel_download(60), "Cancel with nothing downloading does nothing")
    M.SLOW.pop(60, None)

    # the connection closing early with no error isn't taken as a whole file
    import http.server
    class Early(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", "1000"); self.end_headers()
            self.wfile.write(b"x" * 10); self.wfile.flush()
    early = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Early)
    threading.Thread(target=early.serve_forever, daemon=True).start()
    short = FAKE / "short.part"
    try:
        api.RomM(f"http://127.0.0.1:{early.server_port}").download("/f", short); msg = ""
    except api.RomMError as e:
        msg = str(e)
    check("cut off" in msg and not short.exists(), f"a file that stops short of its stated size is refused: {msg}")
    early.shutdown()

    api.RomM.RETRY_WAITS = waits
    M.ROMS.pop(60); M.CONTENT.pop(60)
