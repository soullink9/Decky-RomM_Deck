"""The safety checks added after the security review (0.5.8), then disconnecting."""
from backend.harness import *
import ssl, stat as st_
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from romm_deck import api, saves as S


async def run():
    seen = {}  # path -> Authorization header it arrived with

    class Other(BaseHTTPRequestHandler):  # a server that isn't RomM
        def log_message(self, *a): pass
        def do_GET(self):
            seen["other" + self.path] = self.headers.get("Authorization")
            body = b"{}"
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    other = ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()

    class Romm(BaseHTTPRequestHandler):  # "RomM", redirecting
        def log_message(self, *a): pass
        def do_GET(self):
            seen[self.path] = self.headers.get("Authorization")
            where = {"/away": f"http://127.0.0.1:{other.server_port}/stolen", "/stay": "/landing",
                     "/file": "file:///etc/passwd"}.get(self.path)
            if where:
                self.send_response(302); self.send_header("Location", where); self.send_header("Content-Length", "0"); self.end_headers()
                return
            if self.path == "/forbidden":  # a token without the permission this needs
                self.send_response(403); self.send_header("Content-Length", "0"); self.end_headers()
                return
            body = b'"' + b"x" * 100 + b'"' if self.path == "/big" else b"{}"
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    romm = ThreadingHTTPServer(("127.0.0.1", 0), Romm)
    threading.Thread(target=romm.serve_forever, daemon=True).start()
    c = api.RomM(f"http://127.0.0.1:{romm.server_port}", "secret-token")
    c.get("/away")
    check(seen.get("/away") == "Bearer secret-token" and "other/stolen" in seen and seen["other/stolen"] is None,
          f"a redirect to another server doesn't get the token: {seen}")
    c.get("/stay")
    check(seen.get("/landing") == "Bearer secret-token", "a redirect within RomM keeps the token")
    try:
        c.get("/file"); ok = False
    except api.RomMError:
        ok = True
    check(ok, "a redirect to a file: address is refused")
    try:
        c.fetch_bytes("/big", max_bytes=50); ok = False
    except api.RomMError as e:
        ok = "too big" in str(e)
    check(ok and len(c.fetch_bytes("/big", max_bytes=200)) == 102, "fetch_bytes refuses a file over its size limit")
    margin = api.DISK_MARGIN
    api.DISK_MARGIN = 1 << 62
    part = FAKE / "big.part"
    try:
        c.download("/big", part); ok = False
    except api.RomMError as e:
        ok = "free space" in str(e)
    api.DISK_MARGIN = margin
    check(ok and not part.exists(), "a download that doesn't fit on the disk stops, and leaves no partial file")
    check(c.same_server(f"https://127.0.0.1:{romm.server_port}/x") and not c.same_server(f"http://127.0.0.1:{other.server_port}/x")
          and not api.RomM("https://romm.lan").same_server("http://romm.lan/x"), "same_server: http->https upgrade only")
    try:
        c.get("/forbidden"); msg = ""
    except api.RomMError as e:
        msg = str(e)
    check("missing a permission" in msg and "pair again" in msg, f"a token without a permission: said so in words: {msg}")
    romm.shutdown(); other.shutdown()

    # a token RomM no longer accepts (expired or revoked): the panel says to pair again
    good = config.load("settings")
    config.save("settings", {**good, "token": "rmm_revoked"})
    e = await P.collections()
    check("no longer accepts this device" in e.get("error", "") and "pair again" in e["error"], f"a revoked token: pair again: {e}")
    config.save("settings", good)
    try:
        api.RomM(URL).exchange_pair_code("NOT-A-CODE"); msg = ""
    except api.RomMError as e:
        msg = str(e)
    check("pair again" not in msg and "Invalid" in msg, f"a wrong pairing code (no token yet) keeps RomM's own words: {msg}")

    # an HTTPS certificate that isn't trusted: plain words, not Python's
    cert_error = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    cert_error.verify_message = "self-signed certificate"
    msg = api._unreachable(cert_error)
    check(msg.startswith("RomM's HTTPS certificate isn't trusted (self-signed certificate)") and "http://" in msg,
          f"an untrusted certificate is explained: {msg}")
    check(api._unreachable("timed out") == "Can't reach RomM: timed out", "other network errors keep their reason")

    # the address typed at Connect
    for url in ("http://", "https://:8080", "ftp://romm.lan", "http://romm.lan:99999", "http://user:pw@romm.lan",
                "http://romm.lan/?x=1", "http://romm.lan:port"):
        r = await P.connect(url, "abcd-1234")
        check(not r["ok"] and "isn't a server address" in r["error"], f"an address that can't work is refused at Connect: {url}")
    check(all(api.valid_address(u) for u in ("http://192.168.1.10:8080", "https://romm.example.com", "http://romm.lan/romm",
                                             "http://[::1]:8080")), "real addresses are accepted (with a port, a sub-path, IPv6)")
    check((await P.status())["connected"], "a refused address leaves the existing connection alone")

    # RomM's file names are bare names
    bad = []
    for name in ("../evil", "a/b.gba", "..", ".", "", "x\\y", "nul\0"):
        try:
            library.bare_name(name); bad.append(name)
        except ValueError:
            pass
    check(not bad and library.bare_name("Pokemon Emerald (USA).gba") == "Pokemon Emerald (USA).gba", f"unsafe RomM file names refused: {bad}")

    # zips from RomM are checked entry by entry before anything is written
    def make_zip(entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, data, mode in entries:
                info = zipfile.ZipInfo(name)
                if mode:
                    info.external_attr = mode << 16
                z.writestr(info, data)
        path = FAKE / "t.zip"; path.write_bytes(buf.getvalue()); return path
    out = FAKE / "unzip-test"
    for what, entries in {
        "..": [("ok.txt", b"1", 0), ("../escaped.txt", b"x", 0)],
        "absolute": [("/tmp/abs.txt", b"x", 0)],
        "backslash ..": [("..\\escaped.txt", b"x", 0)],
        "symlink": [("link", b"/etc/passwd", 0o120777)],
        "twice": [("a.txt", b"1", 0), ("./a.txt", b"2", 0)],
    }.items():
        shutil.rmtree(out, ignore_errors=True)
        try:
            library.safe_extract(make_zip(entries), out); ok = False
        except ValueError:
            ok = True
        check(ok and not (FAKE / "escaped.txt").exists() and not (out / "ok.txt").exists(), f"zip with {what} refused before writing anything")
    shutil.rmtree(out, ignore_errors=True)
    library.safe_extract(make_zip([("Disc/", b"", 0), ("Disc/1.cue", b"cue", 0o100644), ("game.m3u", b"Disc/1.cue", 0)]), out)
    check((out / "Disc/1.cue").read_bytes() == b"cue" and (out / "game.m3u").exists(), "an ordinary zip still unpacks")

    # save zips: keys checked before any is used
    for what, entries in {"..": [("saves/../../x", b"x", 0)], "no folder label": [("x.sav", b"x", 0)],
                          "absolute": [("/saves/x", b"x", 0)], "symlink": [("saves/l", b"/etc/passwd", 0o120777)]}.items():
        try:
            S._read_zip(make_zip(entries).read_bytes()); ok = False
        except ValueError:
            ok = True
        check(ok, f"save zip with {what} refused")
    check(S._read_zip(make_zip([("GC/USA/Card A/x.gci", b"g", 0)]).read_bytes()) == {"GC/USA/Card A/x.gci": b"g"}, "a good save zip reads")
    check(S._unpack("../x.srm", b"x", "saves", {"saves": "saves"}) is None, "a single save named with a path is skipped")

    # sync.json from before 0.5.8 remembers SHA-1s: an unchanged file still reads as unchanged
    f = FAKE / "save.srm"; f.write_bytes(b"save-data")
    old = hashlib.sha1(b"save-data").hexdigest(); now = S._hash_file(f)
    check(len(now) == 64 and S._same(old, now, f) and S._same(now, now, f), "SHA-1 from an older sync.json still matches an unchanged save")
    f.write_bytes(b"changed")
    check(not S._same(old, S._hash_file(f), f) and not S._same(None, now, f), "...and a changed save doesn't")

    # the stores are private; other files keep their permissions
    mode = lambda p: p.stat().st_mode & 0o777
    check(mode(config.SETTINGS_DIR / "settings.json") == 0o600, f"settings.json (the token) is 0600: {oct(mode(config.SETTINGS_DIR / 'settings.json'))}")
    (config.SETTINGS_DIR / "settings.json").chmod(0o644); config.secure_stores()
    check(mode(config.SETTINGS_DIR / "settings.json") == 0o600, "an older, readable settings.json is made private at start")
    ini = FAKE / "emu.ini"; ini.write_text("a=1\n"); ini.chmod(0o644); config.write_atomic(ini, "a=2\n")
    check(mode(ini) == 0o644 and ini.read_text() == "a=2\n" and not list(FAKE.glob(".emu.ini.*")), "an emulator's file keeps its permissions when rewritten")

    # one download of a game at a time
    with library._downloading(1):
        try:
            with library._downloading(1): ok = False
        except ValueError:
            ok = True
        with library._downloading(2): pass
    check(ok, "the same game can't download twice at once (another game can)")

    # RomM's platform folder name can't send the search for a game outside Emulation/roms
    (HOME / "secret.txt").write_text("x"); (HOME / "sub").mkdir(exist_ok=True); (HOME / "sub/notes.txt").write_text("x")
    for slug in (str(HOME), "../../..", "../../../sub"):
        for fs in ("secret.txt", "notes.txt"):
            r = {"id": 900, "platform_fs_slug": slug, "platform_slug": "nope", "fs_name": fs, "fs_name_no_ext": Path(fs).stem,
                 "name": Path(fs).stem, "files": [{"file_name": fs}]}
            check(library.local_copy(r) is None and not library.files_on_pc(r), f"platform folder {slug!r} never finds {fs} outside Emulation/roms")

    # RomM's game ids are numbers: anything else is never stored, nor used in a path
    check([library._rom_id({"id": v}) for v in (7, "8", "../x", "/home", -1, True, None, "١")] == [7, 8, None, None, None, None, None, None],
          "only whole-number ids are taken from RomM")
    keep = FAKE / "keep-me"; keep.mkdir(exist_ok=True); (keep / "f").write_text("x")
    rel = os.path.relpath(keep, metadata.SHOTS)
    check(metadata.screenshots(None, rel, []) == [] and (keep / "f").exists(), "a screenshot folder named by an odd id is never cleaned up")

    # achievement badges: only RetroAchievements' pictures are shown
    check(metadata._badge("https://media.retroachievements.org/Badge/1.png") and not metadata._badge("http://media.retroachievements.org/Badge/1.png")
          and not metadata._badge("https://evil.example/b.png") and not metadata._badge("https://media.retroachievements.org.evil.example/b.png")
          and not metadata._badge("https://x@media.retroachievements.org/b.png") and not metadata._badge(None), "badge pictures: RetroAchievements over https only")

    # links for the Steam page's buttons: RomM's ids can't point them elsewhere
    links = dict(metadata.links({"id": 3, "ra_id": "1/../../evil", "hltb_id": "2?x=y", "youtube_video_id": "a&b"}, "http://romm.lan"))
    check(links["RomM"] == "http://romm.lan/rom/3" and links["RetroAchievements"] == "https://retroachievements.org/game/1%2F..%2F..%2Fevil"
          and links["HowLongToBeat"].endswith("/game/2%3Fx%3Dy") and links["Trailer"].endswith("v=a%26b"), f"link ids are quoted: {links}")

    await P.disconnect(); check(not (await P.status())["connected"], "disconnect")
    e = await P.collections(); check("error" in e, f"calls without connection return an error: {e}")
