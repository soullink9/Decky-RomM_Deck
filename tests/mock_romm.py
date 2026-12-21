"""Minimal fake RomM (only the endpoints the plugin uses) for offline testing."""
import io, json, re, sys, threading, zipfile
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

TOKEN = "rmm_testtoken"
VERSION = ["5.5.2"]  # what /api/heartbeat says
CLOCK = [datetime(2026, 10, 1, tzinfo=timezone.utc)]


def tick():
    CLOCK[0] += timedelta(minutes=1)
    return CLOCK[0].isoformat()


def rom(id, name, slug, fs_slug, fs_name, ext, multi=False, size=1000):
    return dict(id=id, name=name, platform_slug=slug, platform_fs_slug=fs_slug, platform_id={"gba": 1, "psx": 2, "ngc": 3, "switch": 4, "pico": 5, "nds": 7, "ps3": 8}[slug],
                platform_display_name=slug.upper(), fs_name=fs_name, fs_name_no_ext=fs_name.rsplit(".", 1)[0] if not multi else fs_name,
                fs_extension=ext, fs_size_bytes=size, has_multiple_files=multi, files=[], path_cover_large=f"/assets/romm/resources/roms/{id}/cover/big.png?ts=1")


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


ROMS = {
    1: rom(1, "Pokemon Emerald", "gba", "gba", "Pokemon Emerald (USA).gba", "gba"),
    2: rom(2, "Final Fantasy VII", "psx", "psx", "Final Fantasy VII (USA)", "", multi=True),
    3: rom(3, "Wind Waker", "ngc", "gc", "Wind Waker (USA).rvz", "rvz"),
    4: {**rom(4, "Zelda TOTK", "switch", "switch", "Zelda TOTK.nsp", "nsp"), "title_id": "0100F4700B2E0000"},
    5: rom(5, "Crash", "psx", "psx", "Crash (USA).zip", "zip"),
    6: rom(6, "Some Pico Game", "pico", "pico8", "game.p8", "p8"),
    7: rom(7, "Pokemon Platinum", "nds", "nds", "Pokemon Platinum (USA).nds", "nds"),
}
CONTENT = {
    1: b"GBA" * 1000,
    2: zipped({"Final Fantasy VII (USA) (Disc 1).chd": b"d1", "Final Fantasy VII (USA) (Disc 2).chd": b"d2",
               "Final Fantasy VII (USA).m3u": b"Final Fantasy VII (USA) (Disc 1).chd\nFinal Fantasy VII (USA) (Disc 2).chd\n"}),
    3: b"RVZ" * 10,
    4: b"NSP" * 10,
    5: zipped({"Crash (USA).cue": b"cue", "Crash (USA).bin": b"bin"}),
    6: b"p8",
    7: b"NDS" * 10,
}
# games only reachable by platform/search (not in a collection), already on the PC
PAGE_MAX = 1000  # RomM's cap on `limit` for /api/roms

EXTRA_ROMS = [
    rom(50, "Metroid Fusion", "gba", "gba", "Metroid Fusion (USA).gba", "gba"),
    rom(51, "Spyro", "psx", "psx", "Spyro (USA).cue", "cue"),
    rom(52, "Not On PC", "gba", "gba", "Not On PC.gba", "gba"),
]
COLLECTIONS = [{"id": 10, "name": "Favorites", "rom_ids": [1, 2, 3, 4, 5, 6, 7]}]
SMART = [{"id": 20, "name": "Recently added", "rom_ids": [1]}]
FIRMWARE = {4: [{"id": 100, "file_name": "prod.keys"}], 1: [{"id": 101, "file_name": "gba_bios.bin"}]}
ASSETS = {"saves": [], "states": []}  # each: dict(id, rom_id, emulator, file_name, updated_at, data)
NEXT_ID = [1000]
UPLOADS = []
FILES = {}  # file id -> bytes
FILE_REQUESTS = []
FAIL_UPLOADS = [False]
# Interrupted downloads: CUT[key] = bytes to send before dropping the connection (once per entry in the list),
# where key is the rom id (or "file:<id>" for one file of a multi-file game). RANGES logs the Range headers asked.
CUT = {}
RANGES = []
SLOW = {}  # key -> seconds to wait between 4 KB pieces (a download slow enough to cancel)
# The user's own data per game (RomM's rom_user) and play sessions, as RomM's /props and /api/play-sessions keep them.
ROM_USER = {}  # rom id -> dict
PLAY_SESSIONS = []  # each: dict(rom_id, start_time, end_time, duration_ms)
USER_WRITE = [True]  # False: the token lacks roms.user.write (403 on both)
PLAYS_DOWN = [False]  # True: /api/play-sessions answers 503


def rom_user(rid):
    return ROM_USER.setdefault(rid, dict(id=rid, user_id=1, rom_id=rid, last_played=None, is_main_sibling=False,
                                         backlogged=False, now_playing=False, hidden=False, rating=0, difficulty=0,
                                         completion=0, status=None, pinned_media=None))


def parse_multipart(body, ctype):
    boundary = re.search(r"boundary=(.+)", ctype).group(1).encode()
    for part in body.split(b"--" + boundary):
        if b"filename=" in part:
            head, _, data = part.partition(b"\r\n\r\n")
            fname = re.search(rb'filename="([^"]*)"', head).group(1).decode()
            return fname, data[:-2] if data.endswith(b"\r\n") else data
    raise ValueError("no file")


ME = {"id": 1, "username": "me", "ra_progression": None}  # RomM user (RetroAchievements progress when linked)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, key, data):
        """One file from RomM's disk, the way nginx sends it: an ETag, and Range/If-Range honoured."""
        import hashlib, time
        etag = '"' + hashlib.sha1(data).hexdigest()[:16] + '"'
        asked = self.headers.get("Range")
        RANGES.append((key, asked, self.headers.get("If-Range")))
        start = 0
        m = re.fullmatch(r"bytes=(\d+)-", asked or "")
        if m and self.headers.get("If-Range") in (None, etag):
            start = int(m[1])
            if start >= len(data):
                self.send_response(416); self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0"); self.end_headers()
                return
        body = data[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("ETag", etag)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.end_headers()
        cut = CUT.get(key)
        if cut:
            self.wfile.write(body[:cut.pop(0)])
            self.wfile.flush()
            self.close_connection = True
            import socket
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if key in SLOW:
            for i in range(0, len(body), 4096):
                self.wfile.write(body[i:i + 4096]); self.wfile.flush()
                time.sleep(SLOW[key])
            return
        self.wfile.write(body)

    def authed(self):
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self.send(401, {"detail": "Not authenticated"})  # (RomM's answer to a token it doesn't know)
            return False
        return True

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); p = u.path
        if p == "/api/heartbeat":  # (no token needed)
            return self.send(200, {"SYSTEM": {"VERSION": VERSION[0], "GIT_BRANCH": None, "SHOW_SETUP_WIZARD": False}})
        if p.startswith("/assets/romm/resources/roms/"):
            return self.send(200, raw=b"\x89PNG fake", ctype="image/png")
        if not self.authed():
            return
        if p == "/api/users/me":
            return self.send(200, ME)
        if p == "/api/collections":
            return self.send(200, COLLECTIONS)
        if p == "/api/collections/smart":
            return self.send(200, SMART)
        if p == "/api/platforms":
            plats = {}
            for r in list(ROMS.values()) + EXTRA_ROMS:
                pl = plats.setdefault(r["platform_id"], {"id": r["platform_id"], "name": r["platform_display_name"], "custom_name": None, "rom_count": 0})
                pl["rom_count"] += 1
            return self.send(200, list(plats.values()))
        if p == "/api/roms":
            allr = list(ROMS.values()) + EXTRA_ROMS
            if "platform_ids" in q:
                items = [r for r in allr if r["platform_id"] == int(q["platform_ids"][0])]
            elif "search_term" in q:
                items = [r for r in allr if q["search_term"][0].lower() in r["name"].lower()]
            else:
                cid = int((q.get("collection_id") or q.get("smart_collection_id"))[0])
                ids = next(c["rom_ids"] for c in COLLECTIONS + SMART if c["id"] == cid)
                items = [ROMS[i] for i in ids]
            limit, offset = int(q.get("limit", ["50"])[0]), int(q.get("offset", ["0"])[0])
            if not 1 <= limit <= PAGE_MAX:  # like RomM's PageParams: limit le=1000
                return self.send(422, {"detail": [{"type": "less_than_equal", "loc": ["query", "limit"]}]})
            return self.send(200, {"items": items[offset:offset + limit], "total": len(items), "limit": limit, "offset": offset})
        m = re.fullmatch(r"/api/roms/(\d+)", p)
        if m:
            found = {r["id"]: r for r in list(ROMS.values()) + EXTRA_ROMS}.get(int(m[1]))
            return self.send(200, {**found, "rom_user": rom_user(found["id"])}) if found else self.send(404, {"detail": f"Rom with ID {m[1]} not found"})
        m = re.fullmatch(r"/api/roms/(\d+)/content/(.+)", p)
        if m and "file_ids" in q:  # one file of a multi-file game
            f = next(f for f in ROMS[int(m[1])]["files"] if str(f["id"]) == q["file_ids"][0])
            assert unquote(m[2]) == f["file_name"], m[2]
            FILE_REQUESTS.append(f["file_name"])
            return self.send_file(f"file:{f['id']}", FILES[f["id"]])
        if m:
            assert unquote(m[2]) == ROMS[int(m[1])]["fs_name"], m[2]
            if ROMS[int(m[1])].get("has_multiple_files"):  # a zip RomM builds as it sends it: no ranges
                return self.send(200, raw=CONTENT[int(m[1])], ctype="application/zip")
            return self.send_file(int(m[1]), CONTENT[int(m[1])])
        if p == "/api/firmware":
            return self.send(200, FIRMWARE.get(int(q["platform_id"][0]), []))
        m = re.fullmatch(r"/api/firmware/(\d+)/content/(.+)", p)
        if m:
            return self.send(200, raw=b"FW" + m[1].encode(), ctype="application/octet-stream")
        m = re.fullmatch(r"/api/(saves|states)", p)
        if m:
            rid = int(q["rom_id"][0])
            return self.send(200, [{k: v for k, v in a.items() if k != "data"} for a in ASSETS[m[1]] if a["rom_id"] == rid])
        m = re.fullmatch(r"/api/(saves|states)/(\d+)/content", p)
        if m:
            a = next(a for a in ASSETS[m[1]] if a["id"] == int(m[2]))
            return self.send(200, raw=a["data"], ctype="application/octet-stream")
        self.send(404, {"detail": "nope " + p})

    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query); p = u.path
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if p == "/api/client-tokens/exchange":
            code = json.loads(body)["code"].replace("-", "").upper()
            if code == "ABCD1234":
                return self.send(200, {"raw_token": TOKEN})
            return self.send(404, {"detail": "Invalid or expired pairing code"})
        if not self.authed():
            return
        if p == "/api/play-sessions":  # like RomM: a batch of at most 100, deduplicated by (rom, start time)
            if not USER_WRITE[0]:
                return self.send(403, {"detail": "Forbidden"})
            if PLAYS_DOWN[0]:
                return self.send(503, {"detail": "down"})
            sessions = json.loads(body)["sessions"]
            if not 1 <= len(sessions) <= 100:
                return self.send(400, {"detail": "bad batch"})
            results = []
            for i, e in enumerate(sessions):
                start, end = datetime.fromisoformat(e["start_time"]), datetime.fromisoformat(e["end_time"])
                if end <= start or start.tzinfo is None:
                    return self.send(422, {"detail": "end_time must be after start_time"})
                if any(x["rom_id"] == e["rom_id"] and x["start_time"] == start for x in PLAY_SESSIONS):
                    results.append({"index": i, "status": "duplicate"}); continue
                PLAY_SESSIONS.append({**e, "start_time": start, "end_time": end})
                if e["rom_id"] in ROMS or e["rom_id"] in {r["id"] for r in EXTRA_ROMS}:
                    u = rom_user(e["rom_id"]); u.update(last_played=end.isoformat(), now_playing=True)
                    if u["status"] in (None, "finished"):
                        u["status"] = "incomplete"
                results.append({"index": i, "status": "created", "id": len(PLAY_SESSIONS)})
            return self.send(201, {"results": results, "created_count": sum(r["status"] == "created" for r in results),
                                   "skipped_count": sum(r["status"] != "created" for r in results)})
        m = re.fullmatch(r"/api/(saves|states)", p)
        if m and FAIL_UPLOADS[0]:
            return self.send(500, {"detail": "disk full"})
        if m:
            kind = m[1]
            fname, data = parse_multipart(body, self.headers["Content-Type"])
            rid, emu = int(q["rom_id"][0]), q.get("emulator", [None])[0]
            existing = next((a for a in ASSETS[kind] if a["rom_id"] == rid and a["emulator"] == emu and a["file_name"] == fname), None)
            if existing:
                existing.update(data=data, updated_at=tick())
                a = existing
            else:
                NEXT_ID[0] += 1
                a = dict(id=NEXT_ID[0], rom_id=rid, emulator=emu, file_name=fname, updated_at=tick(), data=data)
                ASSETS[kind].append(a)
            UPLOADS.append((kind, rid, emu, fname))
            return self.send(200, {k: v for k, v in a.items() if k != "data"})
        self.send(404, {"detail": "nope"})


    def do_PUT(self):
        u = urlparse(self.path); p = u.path
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self.authed():
            return
        m = re.fullmatch(r"/api/roms/(\d+)/props", p)
        if m:
            if not USER_WRITE[0]:
                return self.send(403, {"detail": "Forbidden"})
            rid = int(m[1])
            if rid not in ROMS and rid not in {r["id"] for r in EXTRA_ROMS}:
                return self.send(404, {"detail": "not found"})
            data = json.loads(body)
            allowed = {"is_main_sibling", "backlogged", "now_playing", "hidden", "rating", "difficulty", "completion", "status", "pinned_media"}
            if set(data) - allowed or ("rating" in data and not 0 <= data["rating"] <= 10) or \
                    ("status" in data and data["status"] not in (None, "incomplete", "finished", "completed_100", "retired", "never_playing")):
                return self.send(422, {"detail": "bad props"})
            rom_user(rid).update(data)
            return self.send(200, rom_user(rid))
        self.send(404, {"detail": "nope"})


def serve(port=0):
    """Start the fake RomM on 127.0.0.1; port 0 (the default) takes a free one: srv.server_port says which."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def free_udp_port():
    """A UDP port nobody on this machine is using right now, for the motion server under test (the tests may run
    twice at once on one runner, e.g. the test and release workflows, so a fixed port could be taken)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
