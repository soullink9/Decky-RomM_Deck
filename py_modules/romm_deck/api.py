"""A very small RomM API client.

Standard library only: Decky runs the backend on its own bundled Python, where extra packages
can't be installed, and the game launcher runs on the system Python, which may not have them either.
"""
import http.client
import json
import os
import re
import shutil
import ssl
import threading
import uuid
import urllib.error
import urllib.parse
import urllib.request

from . import config

# Decky ships its own Python, which may not find the system certificates on its own.
_CA_FILES = ("/etc/pki/tls/certs/ca-bundle.crt", "/etc/ssl/certs/ca-certificates.crt")


def _ssl_context():
    """TLS settings that trust the system's certificate store, wherever this distro keeps it."""
    for ca in _CA_FILES:
        if os.path.exists(ca):
            return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


# Size limits on what RomM sends, so a broken or hostile server can't fill the memory or the disk.
MAX_JSON = 256 * 1024 * 1024        # one JSON answer (a 10,000-game list with its files is far smaller)
MAX_FETCH = 64 * 1024 * 1024        # a small file held in memory: cover art, a screenshot
DISK_MARGIN = 512 * 1024 * 1024     # a download always leaves this much of the disk free


# What RomM means when it refuses this device's token (401: it doesn't know the token any more, because it
# expired, was revoked or deleted; 403: the token works but lacks a permission), in words for the panel.
_REFUSED = {
    401: "RomM no longer accepts this device (its token expired or was revoked). Disconnect and pair again.",
    403: "RomM won't let this device do that: its token is missing a permission. Disconnect and pair again.",
}


def _unreachable(reason):
    """Why RomM couldn't be reached, in words for the panel."""
    if isinstance(reason, ssl.SSLCertVerificationError):
        return (f"RomM's HTTPS certificate isn't trusted ({reason.verify_message}). "
                "If it's self-signed, use RomM's http:// address on your home network instead.")
    return f"Can't reach RomM: {reason}"


def valid_address(url):
    """True for an address the plugin can talk to: http:// or https://, a server name, a valid port."""
    try:
        u = urllib.parse.urlsplit(url)
        u.port  # (raises ValueError for a port that isn't a number from 0 to 65535)
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.hostname) and not u.username and not u.query and not u.fragment


def _origin(url):
    """(scheme, host, port) of an address, with the default port filled in."""
    u = urllib.parse.urlsplit(url)
    return u.scheme.lower(), (u.hostname or "").lower(), u.port or {"http": 80, "https": 443}.get(u.scheme.lower())


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follows RomM's redirects, but only sends the token to RomM itself: a redirect to any other
    address (another host or port) goes there without it. Only http and https are followed.
    A move from http to https on the same host (a reverse proxy upgrading the connection) keeps it."""

    def __init__(self, client):
        super().__init__()
        self.client = client

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """The next request of a redirect, with the token only if it still goes to RomM."""
        if urllib.parse.urlsplit(newurl).scheme.lower() not in ("http", "https"):
            raise urllib.error.HTTPError(newurl, code, "RomM redirected to a non-web address", headers, fp)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and self.client.token and self.client.same_server(newurl):
            new.add_unredirected_header("Authorization", f"Bearer {self.client.token}")
        return new


class RomMError(Exception):
    """Anything that went wrong talking to RomM, with a message that can be shown to the user.
    Callers catch this one type to mean "RomM is unreachable or said no", as opposed to a bug."""

    def __init__(self, message, status=None):
        """`status`: RomM's HTTP status, when RomM answered (None when it couldn't be reached)."""
        super().__init__(message)
        self.status = status  # HTTP status from RomM, e.g. 404 when a game was deleted


class DownloadInterrupted(RomMError):
    """A download stopped part way: the connection broke, timed out or RomM went away."""

    def __init__(self, reason, cause=None):
        """`reason`: what happened, in words."""
        super().__init__(f"The download was cut off: {reason}")
        self.reason = reason
        self.cause = cause


class DownloadCancelled(RomMError):
    """The user cancelled a download (see RomM.download's `stop`)."""

    def __init__(self):
        super().__init__("Download cancelled")


class RomM:
    """One RomM server, reached with a client API token (sent as a Bearer token on every request)."""

    def __init__(self, url, token=""):
        """`url`: RomM's address as the user typed it (a trailing slash is fine)."""
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = 30  # seconds; the launcher lowers this so a dead server can't stall a game
        self.ssl = _ssl_context()
        self._opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self.ssl), _Redirects(self))

    def same_server(self, url):
        """Is `url` on this RomM server? Same host and port; http may become https, never the reverse."""
        mine, theirs = _origin(self.url), _origin(url)
        if theirs == mine:
            return True
        upgraded = mine[0] == "http" and theirs[0] == "https" and mine[1] == theirs[1] and theirs[2] in (mine[2], 443)
        return upgraded

    @classmethod
    def from_settings(cls):
        """The server the user paired with in the panel (settings.json), or RomMError if none."""
        s = config.load("settings")
        if not s.get("url") or not s.get("token"):
            raise RomMError("Not connected to RomM yet")
        return cls(s["url"], s["token"])

    # ---------- plumbing ----------

    def _open(self, method, path, params=None, body=None, headers=None, timeout=None):
        """Send one request and return the open response. HTTP and network errors become RomMError,
        so every caller only has one kind of failure to handle. Parameters set to None are left out."""
        url = self.url + path
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        if self.token:
            # "unredirected": a redirect doesn't copy it on its own; _Redirects adds it back for RomM only
            req.add_unredirected_header("Authorization", f"Bearer {self.token}")
        try:
            return self._opener.open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as e:
            detail = e.read(4096).decode(errors="ignore")[:200]
            if self.token and e.code in _REFUSED:
                raise RomMError(_REFUSED[e.code], e.code) from None
            raise RomMError(f"RomM said {e.code}: {detail}", e.code) from None
        except urllib.error.URLError as e:
            raise RomMError(_unreachable(e.reason)) from None

    @staticmethod
    def _read(r, limit, what="RomM's answer"):
        """A whole response, refusing one bigger than `limit` bytes (by its stated size or what arrives)."""
        stated = r.headers.get("Content-Length")
        if stated and stated.isdigit() and int(stated) > limit:
            raise RomMError(f"{what} is too big ({int(stated) // 1048576} MB)")
        data = r.read(limit + 1)
        if len(data) > limit:
            raise RomMError(f"{what} is too big (over {limit // 1048576} MB)")
        return data

    def _json(self, r):
        """A JSON answer, within MAX_JSON."""
        try:
            return json.loads(self._read(r, MAX_JSON))
        except ValueError:
            raise RomMError("RomM's answer isn't valid JSON") from None

    def get(self, path, timeout=None, **params):
        """GET a JSON endpoint; keyword arguments become the query string."""
        with self._open("GET", path, params, timeout=timeout) as r:
            return self._json(r)

    def post_json(self, path, data):
        """POST `data` as JSON and return RomM's JSON answer."""
        body = json.dumps(data).encode()
        with self._open("POST", path, body=body, headers={"Content-Type": "application/json"}) as r:
            return self._json(r)

    def put_json(self, path, data, **params):
        """PUT `data` as JSON (keyword arguments become the query string) and return RomM's JSON answer."""
        body = json.dumps(data).encode()
        with self._open("PUT", path, params, body=body, headers={"Content-Type": "application/json"}) as r:
            return self._json(r)

    def upload(self, path, params, field, filename, data):
        """POST one file as multipart/form-data (how RomM takes save and state uploads).
        Built by hand because the standard library has no multipart encoder."""
        boundary = uuid.uuid4().hex
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        with self._open("POST", path, params, body=body, headers=headers, timeout=300) as r:
            return self._json(r)

    def download(self, path, dest, progress=None, timeout=60, resume=False, stop=None):
        """Stream a file to `dest`. progress(done_bytes, total_bytes) is called as it goes.
        Stops (and deletes the partial file) if it wouldn't fit on the disk with DISK_MARGIN to spare,
        or if RomM sends more than it said it would.

        `resume`: the file is one file on RomM's disk (not a zip RomM builds as it sends it), so an
        interrupted download can continue where it stopped. The connection dropping, timing out or
        RomM going away is retried RETRY_WAITS times, each continuing from the bytes already there;
        after that the partial file is kept, and the next download() of it continues from there too.
        Without `resume` an interrupted download leaves nothing behind, as before.
        `stop`: a threading.Event; once it's set the download stops with DownloadCancelled and the
        partial file is deleted."""
        dest = os.fspath(dest)
        folder = os.path.dirname(dest) or "."
        stop = stop or threading.Event()
        if not resume:
            forget_partial(dest)
        for wait in (*self.RETRY_WAITS, None):
            try:
                return self._download_once(path, dest, folder, progress, timeout, resume, stop)
            except DownloadCancelled:
                forget_partial(dest)
                raise
            except DownloadInterrupted as e:
                if wait is None:
                    raise
                config.log.warning("Download of %s was cut off (%s); continuing in %ss", path, e.reason, wait)
                if stop.wait(wait):
                    forget_partial(dest)
                    raise DownloadCancelled() from None

    # Seconds to wait before each new try of an interrupted download (a Wi-Fi drop, the handheld waking
    # from sleep, RomM restarting): three tries over about a minute, then it's left for the user to retry.
    RETRY_WAITS = (5, 15, 40)

    def _download_once(self, path, dest, folder, progress, timeout, resume, stop):
        """One try of download(): from where the partial file stops, if RomM still has the same file."""
        start, validator = _partial(dest, path) if resume else (0, None)
        headers = {"Range": f"bytes={start}-", "If-Range": validator} if start else {}
        try:
            r = self._open("GET", path, headers=headers, timeout=timeout)
        except RomMError as e:
            if e.status == 416 and start:  # the partial file isn't a beginning of RomM's file any more
                forget_partial(dest)
                return self._download_once(path, dest, folder, progress, timeout, resume, stop)
            if e.status is None and start:  # RomM unreachable part way: what's here is worth keeping
                raise DownloadInterrupted(str(e), e) from None
            raise
        with r:
            total = _stated_size(r)
            if r.status == 206 and (not start or _range_start(r) != (start, total)):
                bad_range = True  # not the part that was asked for
            else:
                bad_range = False
                if r.status != 206:
                    start = 0  # the whole file (RomM's file changed since, or it doesn't do ranges)
                if resume:
                    _remember_partial(dest, path, r.headers.get("ETag") or r.headers.get("Last-Modified"))
                self._stream(r, dest, folder, progress, start, total, resume, stop)
        if bad_range:
            forget_partial(dest)
            if not start:
                raise RomMError("RomM sent part of a file when the whole file was asked for")
            return self._download_once(path, dest, folder, progress, timeout, resume, stop)
        forget_partial(dest, keep_file=True)

    @staticmethod
    def _stream(r, dest, folder, progress, start=0, total=None, keep=False, stop=None):
        """download()'s copying, from the open response `r` into `dest` (appended after `start` bytes
        already there). `total`: the whole file's size, if RomM said. On a network failure while
        reading the file is kept when `keep` is set (DownloadInterrupted); on anything else, or when
        `stop` is set, it's deleted."""
        if total is None:
            total = _stated_size(r)
        try:
            with open(dest, "ab" if start else "wb") as f:
                if start:
                    f.truncate(start)  # (exactly the bytes RomM continues after)
                check_free_space(folder, total - start if total else 0)
                done, checked = start, start
                while True:
                    if stop is not None and stop.is_set():
                        raise DownloadCancelled()
                    try:
                        chunk = r.read1(1024 * 1024) if hasattr(r, "read1") else r.read(1024 * 1024)
                    except (OSError, http.client.HTTPException) as e:
                        raise DownloadInterrupted(_unreachable(e) if isinstance(e, ssl.SSLError) else
                                                  f"the connection broke ({e.__class__.__name__}: {e})", e) from None
                    if not chunk:
                        break
                    done += len(chunk)
                    if total and done > total:
                        raise RomMError(f"RomM sent more than the {total} bytes it announced")
                    if done - checked >= 256 * 1024 * 1024:  # size unknown, or the disk filling up meanwhile
                        check_free_space(folder, len(chunk))
                        checked = done
                    f.write(chunk)
                    if progress:
                        progress(done, total)
                if total and done < total:  # RomM (or a proxy) closed the connection early
                    raise DownloadInterrupted(f"it stopped after {done} of {total} bytes")
        except DownloadInterrupted:
            if not keep:
                _unlink(dest)
            raise
        except BaseException:
            _unlink(dest)
            raise

    def fetch_bytes(self, url_or_path, timeout=None, max_bytes=MAX_FETCH):
        """A small file (cover art, a screenshot, a save) as bytes, up to `max_bytes`. RomM gives
        resource paths both with and without the leading slash, so either is accepted. It's always
        fetched from RomM's own address, whatever the path says."""
        path = url_or_path if url_or_path.startswith("/") else "/" + url_or_path
        with self._open("GET", path, timeout=timeout) as r:
            return self._read(r, max_bytes, "The file from RomM")

    # ---------- RomM endpoints we use ----------

    def exchange_pair_code(self, code):
        """Swap a pairing code (RomM web: Settings > Client API Tokens > Pair device) for a token."""
        return self.post_json("/api/client-tokens/exchange", {"code": code})["raw_token"]

    def version(self):
        """RomM's version as it reports it ("5.5.2", or "development" for a build from source)."""
        data = self.get("/api/heartbeat")
        system = data.get("SYSTEM") if isinstance(data, dict) else None
        return str((system or {}).get("VERSION") or "") if isinstance(system, dict) else ""

    def collections(self):
        """Regular and smart collections together, sorted by name, as the panel lists them."""
        out = []
        for kind, endpoint in (("collection", "/api/collections"), ("smart", "/api/collections/smart")):
            for c in self.get(endpoint):
                out.append({"kind": kind, "id": c["id"], "name": c["name"], "count": len(c.get("rom_ids") or [])})
        return sorted(out, key=lambda c: c["name"].lower())

    def platforms(self):
        """Platforms that have at least one game, sorted by name (the user's own name for it, if set)."""
        out = []
        for p in self.get("/api/platforms"):
            if p.get("rom_count"):
                out.append({"kind": "platform", "id": p["id"], "name": p.get("custom_name") or p["name"], "count": p["rom_count"]})
        return sorted(out, key=lambda p: p["name"].lower())

    # RomM caps `limit` per request (1,000 since late 2026; it answers 422 above that), so lists are
    # fetched a page at a time.
    ROMS_PAGE = 1000

    def roms(self, kind, key):
        """Games in a collection, smart collection or platform, or matching a search.
        Fetched in pages of ROMS_PAGE until RomM has sent them all: the panel shows a whole list at
        once, and leaving out the extras RomM can add (character index, ID index) keeps answers small."""
        param = {"collection": "collection_id", "smart": "smart_collection_id",
                 "platform": "platform_ids", "search": "search_term"}[kind]
        items, offset = [], 0
        while True:
            page = self.get(
                "/api/roms", limit=self.ROMS_PAGE, offset=offset, order_by="name", with_char_index="false",
                with_files="true", with_filter_values="false", with_rom_id_index="false",
                with_total="true" if offset == 0 else "false", **{param: key},
            )
            batch = page.get("items") or []
            items.extend(batch)
            total = page.get("total") if offset == 0 else total
            offset += len(batch)
            if len(batch) < self.ROMS_PAGE or (isinstance(total, int) and offset >= total):
                return items

    def rom(self, rom_id):
        """Everything RomM has on one game (metadata, files, the user's saves, notes...)."""
        return self.get(f"/api/roms/{rom_id}")

    def set_progress(self, rom_id, changes):
        """Change the signed-in user's own data on a game (status, backlog, now playing, rating, completion).
        Needs the roms.user.write permission. Returns RomM's updated copy of that data."""
        return self.put_json(f"/api/roms/{int(rom_id)}/props", changes)

    def me(self):
        """The signed-in RomM user (includes RetroAchievements progress, if linked)."""
        return self.get("/api/users/me")

    def assets(self, kind, rom_id):
        """The user's saves or save states for a game in RomM. kind: 'saves' or 'states'."""
        return self.get(f"/api/{kind}", rom_id=rom_id)

    def firmware(self, platform_id):
        """BIOS and firmware files RomM holds for a platform."""
        return self.get("/api/firmware", platform_id=platform_id)


# The RomM versions this plugin has been tried with: from TESTED_FROM up to, not including, TESTED_BEFORE.
# Another version still connects; Connect only says it hasn't been tried. Move these on when a new RomM is tested.
TESTED_FROM = (5, 4)
TESTED_BEFORE = (5, 6)


def version_warning(version):
    """A few words for Connect when RomM's version is outside the tested range, else "" (also for a version
    that can't be read, such as a development build: nothing useful to say then)."""
    m = re.match(r"v?(\d+)\.(\d+)", version or "")
    if not m:
        return ""
    found = (int(m[1]), int(m[2]))
    tested = f"{TESTED_FROM[0]}.{TESTED_FROM[1]} to {TESTED_BEFORE[0]}.{TESTED_BEFORE[1] - 1}"
    if found < TESTED_FROM:
        return (f"This RomM is {version}, older than the versions RomM Deck is tested with ({tested}). "
                "Updating RomM is recommended; some things may not work until then.")
    if found >= TESTED_BEFORE:
        return (f"This RomM is {version}, newer than the versions RomM Deck is tested with ({tested}). "
                "It will most likely work; if something doesn't, check for a RomM Deck update.")
    return ""


def check_free_space(folder, needed):
    """RomMError unless `needed` more bytes fit in `folder`'s disk with DISK_MARGIN to spare."""
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        return  # can't tell: let the write itself fail if it must
    if needed + DISK_MARGIN > free:
        raise RomMError(f"Not enough free space: needs {(needed + DISK_MARGIN) // 1048576} MB, "
                        f"{free // 1048576} MB free")


# ---------- partial downloads ----------
# A partial file that can continue is listed in partials.json: which RomM address it's a download of,
# and RomM's ETag or Last-Modified for that file. RomM only sends "the rest" while the file is unchanged
# (If-Range); otherwise it sends the whole file again. Kept in the settings, so no extra files appear
# next to the games.

def _partial(dest, path):
    """(bytes already there, validator) for a partial file that can continue, else (0, None)."""
    known = config.load("partials").get(dest)
    try:
        size = os.stat(dest).st_size
    except OSError:
        size = 0
    if not known or known.get("source") != path or not known.get("validator") or not size:
        return 0, None
    return size, known["validator"]


def _remember_partial(dest, path, validator):
    """Note that `dest` is a download of `path` that can continue (if RomM gave a validator)."""
    with config.editing("partials") as partials:
        if validator:
            partials[dest] = {"source": path, "validator": validator}
        else:
            partials.pop(dest, None)


def forget_partial(dest, keep_file=False):
    """Forget a partial download, and delete its file (unless `keep_file`: it's now complete)."""
    dest = os.fspath(dest)
    if dest in config.load("partials"):
        with config.editing("partials") as partials:
            partials.pop(dest, None)
    if not keep_file:
        _unlink(dest)


def partial_size(dest):
    """How many bytes of `dest` are already downloaded and can continue (0 if none)."""
    dest = os.fspath(dest)
    if dest not in config.load("partials"):
        return 0
    try:
        return os.stat(dest).st_size
    except OSError:
        return 0


def _unlink(path):
    """Delete a file if it's there."""
    try:
        os.unlink(path)
    except OSError:
        pass


def _stated_size(r):
    """The whole file's size RomM stated: Content-Range's total for a partial answer, else Content-Length."""
    whole = _range_start(r)
    if whole:
        return whole[1]
    stated = r.headers.get("Content-Length")
    return int(stated) if stated and stated.isdigit() else 0


def _range_start(r):
    """(first byte, whole size) from a 206 answer's Content-Range ("bytes 100-999/1000"), else None."""
    if getattr(r, "status", 200) != 206:
        return None
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", (r.headers.get("Content-Range") or "").strip())
    return (int(m[1]), int(m[3])) if m else None
