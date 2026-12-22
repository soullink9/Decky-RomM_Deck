"""The Decky backend: every method of Plugin not starting with "_" can be called from the frontend
(src/index.tsx and friends, through Decky's callable()). Events go the other way with decky.emit().

Methods return plain JSON-able values. A failure the user should see comes back as
{"ok": False, "error": ...} or {"error": ...} rather than an exception, so the panel can show it.
Slow work (RomM requests, file copies) runs in a thread with asyncio.to_thread, so Decky's event
loop, which every plugin shares, never blocks.
"""
import asyncio
import json
import os
import re
import threading
import time
from datetime import datetime, timezone

import decky
from romm_deck import autoload, config, library, metadata, motion, plays, presets, saves, session, systems
from romm_deck.api import DISK_MARGIN, DownloadCancelled, DownloadInterrupted, RomM, RomMError, valid_address, version_warning

config.log = decky.logger  # shared code logs into Decky's plugin log

OFFLINE_AFTER = 8  # seconds to wait for RomM before a downloaded game's page opens without it
DETAILS_MAX_AGE = 7 * 86400  # Steam page details are fetched again after a week...
DETAILS_PAGE_AGE = 15 * 60   # ...or when the page is opened and they're older than 15 minutes
# What set_progress may change on RomM (the user's own data on a game), and the values each takes.
PROGRESS_STATUSES = (None, "incomplete", "finished", "completed_100", "retired", "never_playing")
PROGRESS_FIELDS = {
    "status": lambda v: v in PROGRESS_STATUSES,
    "backlogged": lambda v: isinstance(v, bool),
    "now_playing": lambda v: isinstance(v, bool),
    "rating": lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 10,
    "completion": lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100,
}
SAVE_MODES = {  # game_saves() mode -> (direction, force) for saves.sync
    "sync": ("both", False),  # newest wins
    "push": ("push", True),   # this PC wins
    "pull": ("pull", True),   # RomM wins
}


class Plugin:
    """The backend Decky loads. One instance lives as long as the plugin is loaded."""

    _notes = None              # the task passing launcher popups on (started once)
    _fetching_details = False  # a Steam page details fetch is running (only one at a time)
    _counts = None             # RomM's platform and collection counts for the home page...
    _counted_at = 0            # ...and when they were fetched

    async def _main(self):
        """Decky calls this when the plugin loads."""
        self.loop = asyncio.get_running_loop()
        config.secure_stores()  # the token in settings.json is for this user's eyes only
        self.downloading = {}  # rom_id -> percent
        self.download_names = {}  # rom_id -> what the home page calls it while it downloads
        self.download_stops = {}  # rom_id -> threading.Event that cancels its download
        self._cover_failed = set()  # games whose missing cover was already logged
        self.loop.create_task(self.game_closed())  # a game left unfinished by a crash or power-off
        self.loop.create_task(asyncio.to_thread(plays.try_send))  # play time RomM couldn't take before
        if not self._notes:
            self._notes = self.loop.create_task(self._pass_on_notifications())

    async def _unload(self):
        """Decky calls this when the plugin unloads. Nothing to clean up: the frontend undoes its
        Steam changes itself, and a running game's launcher finishes on its own."""

    async def _pass_on_notifications(self):
        """Popups from the launcher (settings/notify/*.json) go to the panel, which shows them."""
        folder = config.SETTINGS_DIR / "notify"
        while True:
            for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
                try:
                    note = json.loads(path.read_text())
                    if time.time() - path.stat().st_mtime < 120:  # old ones (plugin was off) are dropped
                        await decky.emit("notify", note.get("title", "RomM Deck"), note.get("body", ""))
                except (OSError, ValueError):
                    pass
                path.unlink(missing_ok=True)
            await asyncio.sleep(0.5)

    # ---------- connection ----------

    async def status(self):
        """Is the plugin paired with a RomM server, and which one."""
        s = config.load("settings")
        return {"connected": bool(s.get("token")), "url": s.get("url", "")}

    async def connect(self, url, code_or_token):
        """Accepts a pairing code from RomM's web UI, or a client token (rmm_...)."""
        url = url.strip()
        if "://" not in url:
            url = "https://" + url
        if not valid_address(url):
            return {"ok": False, "error": "That isn't a server address. Enter it like http://192.168.1.10:8080 "
                                          "or https://romm.example.com"}
        url = url.rstrip("/")
        code_or_token = code_or_token.strip()
        try:
            client = RomM(url)
            if code_or_token.startswith("rmm_"):  # RomM's client tokens all start like this
                token = code_or_token
            else:
                token = await asyncio.to_thread(client.exchange_pair_code, code_or_token)
            client.token = token
            await asyncio.to_thread(client.collections)  # proves the token works
        except RomMError as e:
            return {"ok": False, "error": str(e)}
        config.save("settings", {**config.load("settings"), "url": url, "token": token})
        try:
            version = await asyncio.to_thread(client.version)
        except RomMError as e:  # (RomM not saying isn't a reason to refuse: connecting worked)
            decky.logger.info("RomM didn't say its version: %s", e)
            return {"ok": True}
        decky.logger.info("Connected to RomM %s", version)
        self.loop.create_task(asyncio.to_thread(plays.try_send))
        warning = version_warning(version)
        return {"ok": True, "version": version, **({"warning": warning} if warning else {})}

    async def disconnect(self):
        """Forget the RomM server and token. Other settings, and every game on the PC, stay."""
        s = config.load("settings")
        s.pop("url", None)
        s.pop("token", None)
        config.save("settings", s)

    # ---------- browsing ----------

    async def collections(self):
        """RomM's collections, regular and smart, for the browse list."""
        return await self._call(lambda c: c.collections())

    async def platforms(self):
        """RomM's platforms that have games, for the browse list."""
        return await self._call(lambda c: c.platforms())

    async def roms(self, kind, key):
        """kind: collection | smart | platform (key is its id) or search (key is the text)."""
        items = await self._call(lambda c: c.roms(kind, key))
        if isinstance(items, dict):  # an error
            return items
        on_pc = await asyncio.to_thread(library.find_existing, items)
        return [{
            "id": r["id"],
            "name": r.get("name") or r["fs_name_no_ext"],
            "platform": r["platform_display_name"],
            "installed": r["id"] in on_pc,
            "cover": r.get("path_cover_small") or r.get("path_cover_large") or "",
        } for r in items]

    async def thumb(self, rom_id, path=""):
        """Small cover art for the panel: {"data": the copy saved on this PC as a data: URL,
        "url": RomM's own address for it}, either "" if unknown. The panel tries them in that order."""
        base = config.load("settings").get("url", "")
        try:
            data, path = await asyncio.to_thread(metadata.thumb, RomM.from_settings(), library.resolve(rom_id), path or "")
        except Exception as e:
            path = getattr(e, "cover_path", path) or ""
            if rom_id not in self._cover_failed:  # once per game, so a long list doesn't flood the log
                self._cover_failed.add(rom_id)
                decky.logger.warning("No cover for rom %s (%s): %s", rom_id, path or "no path", e)
            data = ""
        return {"data": data, "url": _romm_address(base, path)}

    async def steam_details(self):
        """{Steam app id: RomM's details} for RomM Deck's cards, for their Steam pages.
        Kept on the PC (settings/steam-details.json) and refreshed weekly (and when a game is
        played or its page opened, see page_opened); ones not fetched yet arrive later as a
        'steam_details' event, so nothing waits on RomM."""
        games, kept = library.installed(), config.load("steam-details")
        out, missing = {}, []
        for rid, g in games.items():
            if not g.get("app_id"):
                continue
            entry = kept.get(rid)
            if entry:
                out[str(g["app_id"])] = {**entry["details"], "activity": self._with_last_sync(rid, entry["details"])}
            if not entry or time.time() - entry.get("at", 0) > DETAILS_MAX_AGE:
                missing.append(rid)
        self._refresh_details(missing)
        return out

    @staticmethod
    def _with_last_sync(rom_id, details):
        """The game's Activity, plus how its last save sync on this PC went."""
        events = list(details.get("activity") or [])
        st = saves.status(rom_id)
        if not st or not st.get("at"):
            return events
        if st.get("ok"):
            event = {"kind": "sync", "title": "Saves synced with RomM", "body": ""}
        else:
            event = {"kind": "sync-failed", "title": "Save sync didn't finish", "body": st.get("error", "")}
        events.append({"at": int(st["at"]), **event, "by": "", "image": ""})
        events.sort(key=lambda e: e["at"], reverse=True)
        return events

    def _refresh_details(self, ids):
        """Fetch these games' Steam page details from RomM in the background (one fetch at a time:
        a second request while one runs is dropped, the next page view asks again)."""
        if ids and not self._fetching_details:
            self._fetching_details = True
            self.loop.create_task(self._fetch_details(ids))

    async def page_opened(self, app_id):
        """A RomM Deck card's Steam page was opened: catch up on its notes, saves and
        achievements if they're more than 15 minutes old."""
        rid = _rom_for_app(app_id)
        if not rid:
            return
        entry = config.load("steam-details").get(rid)
        if not entry or time.time() - entry.get("at", 0) > DETAILS_PAGE_AGE:
            self._refresh_details([rid])

    async def _fetch_details(self, ids):
        """Fetch and keep the Steam page details of these games, then send them all to the frontend."""
        try:
            client = RomM.from_settings()
            base = config.load("settings").get("url", "")
            ra_progress = _NotAsked
            for rid in ids:
                try:
                    rom = await asyncio.to_thread(client.rom, rid)
                    if rom.get("ra_id") and ra_progress is _NotAsked:  # one ask covers every game
                        ra_progress = await asyncio.to_thread(_retroachievements_progress, client)
                    found = metadata.details(rom, base, None if ra_progress is _NotAsked else ra_progress)
                    found["screenshots"] = await asyncio.to_thread(_copy_screenshots, client, rid, rom)
                except RomMError as e:
                    decky.logger.warning("No RomM details for rom %s: %s", rid, e)
                    continue
                with config.editing("steam-details") as kept:
                    kept[rid] = {"details": found, "at": time.time()}
            self._fetching_details = False  # (before emitting: steam_details() may start the next fetch)
            await decky.emit("steam_details", await self.steam_details())
        except Exception:
            decky.logger.exception("Fetching RomM details for Steam pages failed")
        finally:
            self._fetching_details = False

    async def log_steam_page(self, text):
        """What Steam's page looked like, when RomM Deck couldn't find its place on it (for fixing that)."""
        decky.logger.info("Steam page: %s", str(text)[:4000])

    async def summary(self):
        """Counts for the home page. RomM's are kept for 5 minutes."""
        if time.time() - self._counted_at > 300:
            def count(client):
                """How many platforms (with games) and collections RomM has."""
                platforms = [p for p in client.platforms() if p.get("count", 1)]
                return {"platforms": len(platforms), "collections": len(client.collections())}
            r = await self._call(count)
            if "error" not in r:
                self._counts, self._counted_at = r, time.time()
        return {"on_pc": len(library.installed()), **(self._counts or {})}

    async def match_app(self, app_id, exe, options):
        """The RomM game behind a Steam card (for opening the panel on it), or None."""
        try:
            return await asyncio.to_thread(library.match_shortcut, RomM.from_settings(), app_id, exe or "", options or "")
        except Exception:
            decky.logger.exception("Couldn't match Steam app %s", app_id)
            return None

    async def scan(self):
        """Match every game in RomM against Emulation/roms, platform by platform, and move games
        whose RomM entry was deleted to the entry that matches them now."""
        def run(client):
            """The whole scan, in the worker thread."""
            before = set(library.installed())
            everything = [r for p in client.platforms() for r in client.roms("platform", p["id"])]
            ids = {r["id"] for r in everything}
            relinked, lost = [], []
            for rom_id, g in library.installed().items():
                if int(rom_id) in ids:
                    continue  # still in RomM
                if library.relink(client, rom_id, everything):
                    relinked.append(g["name"])
                else:
                    lost.append(g["name"])
            library.find_existing(everything)
            found = len(set(library.installed()) - before) - len(relinked)
            return {"found": max(found, 0), "relinked": relinked, "lost": lost}
        return await self._call(run)

    async def game(self, rom_id):
        """Everything the panel's game page shows about one game. If RomM no longer has the game
        but it's on this PC, it's moved to the RomM entry that matches its file (see relink). A game on
        this PC whose RomM entry can't be read (RomM is off, say) still gets a page, from what's kept here."""
        rom_id = library.resolve(rom_id)
        on_pc = library.installed().get(str(rom_id))

        def fetch(client):
            """The game from RomM, following a deleted entry to its replacement."""
            usual_timeout = client.timeout
            if on_pc:
                client.timeout = OFFLINE_AFTER  # its page can do without RomM, so don't wait long for it
            try:
                return client.rom(rom_id)
            except RomMError as e:
                if e.status != 404 or not on_pc:
                    raise
                client.timeout = usual_timeout
                new_id = library.relink(client, rom_id)  # its RomM entry was deleted
                if not new_id:
                    raise RomMError("RomM no longer has this game, and no other RomM game matches "
                                    "the file on this PC") from None
                return client.rom(new_id)

        r = await self._call(fetch)
        if "error" in r:
            return await asyncio.to_thread(self._kept_game, rom_id, on_pc, r["error"]) if on_pc else r
        rom_id = r["id"]
        await asyncio.to_thread(library.find_existing, [r])
        local = library.installed().get(str(rom_id))
        space = None if local else await asyncio.to_thread(library.free_space, library.download_folder(r))
        return {
            "id": r["id"],
            "name": r.get("name") or r["fs_name_no_ext"],
            "platform": r["platform_display_name"],
            "platform_id": r["platform_id"],
            "size_mb": round(r["fs_size_bytes"] / 1048576),
            "installed": bool(local),
            "playable": bool(local and local.get("launch")),
            "app_id": local.get("app_id") if local else None,
            "downloading": self.downloading.get(rom_id),
            # an interrupted download that can continue: how much of it is here (bytes)
            "partial_bytes": 0 if local else library.partial_bytes(rom_id),
            "extras": len(library.extra_files(r)),  # Switch updates & DLC in RomM
            "extras_on_pc": sum(1 for p in (local or {}).get("extras", []) if os.path.isfile(p)),
            "extras_dir": str(library.extras_dir() or ""),
            "preset": self._preset_info((local or {}).get("system") or r["platform_slug"]),
            "cover": r.get("path_cover_small") or r.get("path_cover_large") or "",
            "saves": saves.status(rom_id) if local and saves.emu_for(local) else None,
            "syncs": bool(local and saves.emu_for(local)),
            "about": {k: v for k, v in metadata.details(r).items() if k in ("developers", "release_date")},
            "progress": _progress(r.get("rom_user")),
            "played": plays.played().get(str(rom_id)),
            # free space where it would download to (MB), so the page can say when it won't fit
            "free_mb": round(space[0] / 1048576) if space else None,
            "fits": not space or space[0] >= r["fs_size_bytes"] - library.partial_bytes(rom_id) + DISK_MARGIN,
            "running": bool(local) and session.running(str(rom_id)),
            "offline": "",
        }

    def _kept_game(self, rom_id, local, why):
        """A downloaded game's page without RomM: the same fields as `game`, from what's kept on this PC.
        `why`: what went wrong asking RomM, shown on the page as "offline"."""
        can_sync = bool(saves.emu_for(local))
        return {
            "id": rom_id, "name": local["name"], "platform": local["platform"], "platform_id": local.get("platform_id"),
            "size_mb": round(library.disk_bytes(local) / 1048576),
            "installed": True, "playable": bool(local.get("launch")), "app_id": local.get("app_id"),
            "downloading": self.downloading.get(rom_id), "partial_bytes": 0,
            "extras": 0, "extras_on_pc": 0, "extras_dir": "",  # (which updates & DLC there are, only RomM knows)
            "preset": self._preset_info(local.get("system")),
            "cover": "",  # (the copy saved on this PC is used)
            "saves": saves.status(rom_id) if can_sync else None, "syncs": can_sync,
            "about": {"developers": [], "release_date": None}, "progress": _progress(None),
            "played": plays.played().get(str(rom_id)), "free_mb": None, "fits": True,
            "running": session.running(str(rom_id)),
            "offline": why,
        }

    async def set_progress(self, rom_id, field, value):
        """Change one thing RomM keeps about the user and this game: status, backlogged, now_playing,
        rating (0-10, 0 = not rated) or completion (0-100). Returns {"ok", "progress"} or {"ok": False, "error"}."""
        check = PROGRESS_FIELDS.get(field)
        if not check or not check(value):
            return {"ok": False, "error": "That can't be set"}
        rom_id = library.resolve(rom_id)
        try:
            r = await asyncio.to_thread(lambda: RomM.from_settings().set_progress(rom_id, {field: value}))
        except RomMError as e:
            if e.status == 403:
                return {"ok": False, "error": "RomM's token for this device is missing the roms.user.write permission. "
                                              "Make a token with it in RomM, then Disconnect and pair again."}
            return {"ok": False, "error": str(e)}
        return {"ok": True, "progress": _progress(r)}

    def _preset_info(self, platform):
        """The controller preset offered for a platform on this device, for the game page, or None."""
        p = presets.preset_for(platform)
        if not p:
            return None
        return {"platform": platform, "label": p["label"], "about": p["about"], "motion": p["motion"],
                "on": presets.enabled(platform), **presets.status(platform)}

    async def calibrate_motion(self):
        """Guided calibration of the motion sensor; steps arrive as 'calibration' events."""
        def progress(text):
            """Pass a calibration step to the panel (called from the calibration thread)."""
            asyncio.run_coroutine_threadsafe(decky.emit("calibration", text), self.loop)
        try:
            await asyncio.to_thread(motion.calibrate, progress)
            return {"ok": True}
        except motion.SensorError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            decky.logger.exception("Motion calibration failed")
            return {"ok": False, "error": str(e)}

    async def set_preset(self, platform, on):
        """Turn a device controller preset on/off for a platform."""
        try:
            await asyncio.to_thread(presets.set_enabled, platform, on)
            return {"ok": True}
        except Exception as e:
            decky.logger.exception("Controller preset for %s", platform)
            return {"ok": False, "error": str(e)}

    async def downloads(self):
        """What's downloading right now, for the home page."""
        return [{"id": k, "name": self.download_names.get(k, f"RomM game #{k}"), "percent": v}
                for k, v in self.downloading.items()]

    async def installed(self):
        """Every game on this PC, by name, for the "On this PC" list."""
        games = sorted(library.installed().items(), key=lambda item: item[1]["name"].lower())
        return [{"id": int(k), "name": g["name"], "platform": g["platform"], "installed": True} for k, g in games]

    async def drives(self):
        """Free space on the drives games download to (the home page's Storage line)."""
        return await asyncio.to_thread(_drives)

    async def storage(self):
        """The storage page: free space on the drives games download to, and every game on this PC with the
        space it takes and when it was last played here (for choosing what to remove to make room)."""
        def gather():
            """Sizes and free space, in the worker thread (folders are walked to add them up)."""
            drives = _drives()
            played = plays.played()
            games = []
            for rid, g in library.installed().items():
                p = played.get(rid) or {}
                games.append({"id": int(rid), "name": g["name"], "platform": g["platform"], "installed": True,
                              "size_mb": round(library.disk_bytes(g) / 1048576, 1), "last_played": p.get("last") or 0,
                              "played_s": p.get("seconds") or 0, "running": session.running(rid)})
            # least recently played first (never played here counts as oldest), the biggest first among equals
            games.sort(key=lambda x: (x["last_played"], -x["size_mb"]))
            return {"drives": drives, "games": games}
        return await asyncio.to_thread(gather)

    # ---------- download / remove ----------

    async def download(self, rom_id, name=""):
        """Starts in the background; reports with 'progress' and 'downloaded' events."""
        if rom_id not in self.downloading:
            self.downloading[rom_id] = 0
            self.download_names[rom_id] = name or f"RomM game #{rom_id}"
            self.download_stops[rom_id] = threading.Event()
            self.loop.create_task(self._download(rom_id))

    async def download_extras(self, rom_id, name=""):
        """Switch updates & DLC for a game already on the PC (background, like download)."""
        rom_id = library.resolve(rom_id)
        if rom_id not in self.downloading:
            self.downloading[rom_id] = 0
            self.download_names[rom_id] = f"{name or f'RomM game #{rom_id}'} (updates & DLC)"
            self.download_stops[rom_id] = threading.Event()
            self.loop.create_task(self._download(rom_id, extras_only=True))

    async def cancel_download(self, rom_id):
        """Stop a game's download (it ends with a 'downloaded' event saying it was cancelled).
        The partial file is deleted; files of a multi-file game that had already finished stay."""
        stop = self.download_stops.get(rom_id) or self.download_stops.get(library.resolve(rom_id))
        if stop:
            stop.set()
        return bool(stop)

    async def discard_partial(self, rom_id):
        """Delete what an interrupted download of a game left, so it starts from nothing next time."""
        await asyncio.to_thread(library.discard_partial, library.resolve(rom_id))

    # ---------- settings ----------

    async def options(self):
        """The home page's settings: Steam pages and collections on/off, and the Switch updates & DLC folder
        (and whether that folder came from Ryujinx rather than being set here)."""
        s = config.load("settings")
        return {"steam_pages": s.get("steam_pages", True), "collections": s.get("collections", True),
                "send_play_time": plays.enabled(), "play_time": plays.status(),
                "switch_extras_dir": str(library.extras_dir() or ""),
                "switch_extras_dir_from_ryujinx": not s.get("switch_extras_dir") and bool(library.extras_dir())}

    async def set_option(self, key, value):
        """Change one of the settings options() returns (other keys are ignored)."""
        if key not in ("switch_extras_dir", "steam_pages", "send_play_time", "collections"):
            return
        if key == "collections" and not isinstance(value, bool):
            return
        if key == "send_play_time":
            if not isinstance(value, bool):
                return
            if not value:  # off means nothing more goes to RomM, including what was waiting
                with config.editing("plays-pending") as q:
                    q.clear()
        s = config.load("settings")
        s[key] = value.strip() if isinstance(value, str) else value
        config.save("settings", s)

    async def _download(self, rom_id, extras_only=False):
        """A download in the background. Progress goes out as 'progress' events (only when the whole
        percent changes, so the panel isn't flooded), the result as one 'downloaded' event."""
        last_percent = -1

        def progress(done, total):
            """Called from the download thread as bytes arrive."""
            nonlocal last_percent
            percent = int(done * 100 / total) if total else 0
            if percent != last_percent:
                last_percent = self.downloading[rom_id] = percent
                asyncio.run_coroutine_threadsafe(decky.emit("progress", rom_id, percent), self.loop)

        stop = self.download_stops.setdefault(rom_id, threading.Event())
        try:
            client = RomM.from_settings()
            if extras_only:
                n = await asyncio.to_thread(library.download_extras, client, rom_id, progress, stop)
                name = library.installed()[str(rom_id)]["name"]
                await decky.emit("downloaded", rom_id, {"ok": True, "name": name, "playable": False, "extras": n})
                return
            game = await asyncio.to_thread(library.install, client, rom_id, progress, stop)
            await decky.emit("downloaded", rom_id, {"ok": True, "name": game["name"], "playable": bool(game["launch"]),
                                                    "extras": len(game.get("extras", []))})
        except DownloadCancelled:
            decky.logger.info("Download of rom %s cancelled", rom_id)
            await decky.emit("downloaded", rom_id, {"ok": False, "cancelled": True, "error": "Download cancelled"})
        except Exception as e:  # report anything to the panel instead of failing silently
            if isinstance(e, DownloadInterrupted):  # (no bug to trace: the network or RomM went away)
                decky.logger.warning("Download of rom %s failed: %s", rom_id, e)
            else:
                decky.logger.exception("Download of rom %s failed", rom_id)
            error = str(e)
            if isinstance(e, DownloadInterrupted) and library.partial_bytes(rom_id):
                error += ". Press Download again to continue from where it stopped."
            await decky.emit("downloaded", rom_id, {"ok": False, "error": error})
        finally:
            self.downloading.pop(rom_id, None)
            self.download_names.pop(rom_id, None)
            self.download_stops.pop(rom_id, None)

    async def uninstall(self, rom_id):
        """Final save sync, check RomM has every save, then delete saves, game and Steam card.
        Any problem: nothing is deleted and the reason comes back as {"ok": False, "error"}."""
        rom_id = library.resolve(rom_id)
        if session.running(rom_id):
            return {"ok": False, "error": "It's running right now. Close the game first."}
        try:
            r = await asyncio.to_thread(library.uninstall, RomM.from_settings(), rom_id)
            return {"ok": True, **r}
        except Exception as e:
            decky.logger.exception("Uninstall stopped for rom %s", rom_id)
            return {"ok": False, "error": str(e)}

    async def take_over(self, rom_id, app_id, exe, options, start_dir):
        """Make an existing Steam card start through RomM Deck (see library.take_over)."""
        rom_id = library.resolve(rom_id)
        try:
            return await asyncio.to_thread(library.take_over, rom_id, app_id, exe, options, start_dir)
        except Exception as e:
            decky.logger.exception("Couldn't take over card %s", app_id)
            return {"error": str(e)}

    async def taken_over(self):
        """Cards RomM Deck has taken over, so the frontend can check they still point at it."""
        return library.taken_over()

    async def card(self, rom_id):
        """Steam card details, or None if the game has no emulator set up."""
        rom_id = library.resolve(rom_id)
        game = library.installed().get(str(rom_id))
        if not game or not game.get("launch"):
            return None
        return {"name": game["name"], "collections": library.collection_names(game), **library.shortcut(rom_id)}

    async def card_collections(self, cards):
        """For each Steam card ({app_id, exe, options}), the names its platform's collection can have, or
        None for a card that isn't a game (see library.card_collections)."""
        return await asyncio.to_thread(library.card_collections, cards)

    async def log_collections(self, text):
        """What a check of Steam's collections did, or why Steam didn't take a card (for fixing that)."""
        decky.logger.info("Steam collections: %s", str(text)[:4000])

    async def set_app_id(self, rom_id, app_id):
        """Remember the Steam card the frontend just made for a game."""
        rom_id = library.resolve(rom_id)
        library.set_app_id(rom_id, app_id)

    async def cover(self, rom_id):
        """Cover art for a new Steam card, or None (the card then just has no artwork)."""
        rom_id = library.resolve(rom_id)
        try:
            return await asyncio.to_thread(metadata.cover, RomM.from_settings(), rom_id)
        except Exception:
            return None

    async def bios(self, platform_id):
        """Download a platform's BIOS files from RomM into Emulation/bios."""
        names = await self._call(lambda c: library.install_firmware(c, platform_id))
        if isinstance(names, dict):
            return names
        return {"ok": True, "count": len(names)}

    # ---------- saves ----------

    async def game_saves(self, rom_id, mode):
        """One game's saves. mode: sync (newest wins) | push (this PC wins) | pull (RomM wins).
        push and pull keep the losing side's copy on RomM as backup-<time>-<name>."""
        rom_id = library.resolve(rom_id)
        game = library.installed().get(str(rom_id))
        if not game or not saves.emu_for(game):
            return {"ok": False, "error": "Saves aren't synced for this game"}
        direction, force = SAVE_MODES[mode]
        try:
            r = await asyncio.to_thread(saves.sync, RomM.from_settings(), str(rom_id), game, direction, force)
            return {"ok": True, **r}
        except Exception as e:
            decky.logger.exception("Saves (%s) failed for rom %s", mode, rom_id)
            return {"ok": False, "error": str(e)}

    async def game_closed(self, app_id=None):
        """Steam says a game stopped (the panel listens for that). Pushes its saves and puts
        controller settings back, in case Steam's "Exit game" closed our launcher before it could.
        Waits for the emulator to finish writing (and for the launcher, if it's still doing this).
        Then the game's Steam page catches up (new saves, last played)."""
        for _ in range(60):  # up to ~3 minutes
            try:
                await asyncio.to_thread(session.finish)
            except Exception:
                decky.logger.exception("Finishing a closed game failed")
            if not session.pending():
                break
            await asyncio.sleep(3)
        rid = _rom_for_app(app_id)
        if rid:
            self._refresh_details([rid])

    # ---------- emulator settings ----------

    async def autoload_status(self):
        """Emulators still set to load the last save state when a game starts."""
        return await asyncio.to_thread(autoload.status)

    async def autoload_off(self):
        """Turn off "load the last state on start" everywhere; returns the emulators changed."""
        return await asyncio.to_thread(autoload.turn_off)

    async def sync_saves(self, rom_id=None):
        """Sync one game, or every downloaded game when rom_id is None."""
        games = library.installed()
        ids = [str(rom_id)] if rom_id else list(games)
        done, failed = 0, []
        for rid in ids:
            game = games.get(rid)
            if not game or not saves.emu_for(game):
                continue
            try:
                await asyncio.to_thread(saves.sync, RomM.from_settings(), rid, game)
                done += 1
            except Exception as e:
                decky.logger.exception("Save sync failed for rom %s", rid)
                failed.append(f"{games[rid]['name']}: {e}")
        if rom_id is None:
            await asyncio.to_thread(plays.try_send)
        return {"done": done, "failed": failed}

    # ---------- helper ----------

    async def _call(self, fn):
        """Run a RomM request off the event loop; errors come back as {'error': ...}."""
        try:
            return await asyncio.to_thread(fn, RomM.from_settings())
        except RomMError as e:
            return {"error": str(e)}


# ---------- helpers ----------

_NotAsked = object()  # (RetroAchievements progress not asked for yet; None means "asked, none")


def _drives():
    """[{label, path, free_mb, total_mb}] for the drives games (and Switch updates & DLC) download to; a
    drive both are on is listed once."""
    places = [("Games", config.emudeck()["roms"])]
    if library.extras_dir():
        places.append(("Switch updates & DLC", library.extras_dir()))
    drives, seen = [], set()
    for label, folder in places:
        space = library.free_space(folder)
        if not space or space[2] in seen:
            continue
        seen.add(space[2])
        drives.append({"label": label, "path": str(folder), "free_mb": round(space[0] / 1048576),
                       "total_mb": round(space[1] / 1048576)})
    return drives


def _progress(rom_user):
    """The user's own data on a game, as RomM keeps it (its rom_user), for the panel; RomM's last-played
    time as epoch seconds (0 if never)."""
    u = rom_user if isinstance(rom_user, dict) else {}
    last = 0
    if u.get("last_played"):
        try:
            when = re.sub(r"\.\d+", "", str(u["last_played"]).replace("Z", "+00:00"))  # (3.10 is picky)
            dt = datetime.fromisoformat(when)
            last = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            pass
    status = u.get("status")
    return {"status": status if status in PROGRESS_STATUSES else None, "backlogged": bool(u.get("backlogged")),
            "now_playing": bool(u.get("now_playing")), "rating": _int(u.get("rating"), 0, 10),
            "completion": _int(u.get("completion"), 0, 100), "last_played": last}


def _int(v, low, high):
    """A whole number from RomM kept within low..high (low if it isn't one)."""
    return min(max(v, low), high) if isinstance(v, int) and not isinstance(v, bool) else low


def _rom_for_app(app_id):
    """The rom id (as installed.json keys it) of the game with this Steam card, or None."""
    if not app_id:
        return None
    for rid, g in library.installed().items():
        if str(g.get("app_id")) == str(app_id):
            return rid
    return None


def _romm_address(base, path):
    """RomM's own address for a resource path (paths come with or without a leading slash)."""
    if not base or not path:
        return ""
    return base + (path if path.startswith("/") else "/" + path)


def _retroachievements_progress(client):
    """The user's RetroAchievements progress from RomM, or None if RomM won't say (no account linked,
    or the token lacks the me.read permission); the rest of the Activity list works without it."""
    try:
        return client.me().get("ra_progression")
    except RomMError as e:
        decky.logger.info("No RetroAchievements progress from RomM: %s", e)
        return None


def _copy_screenshots(client, rom_id, rom):
    """Copies of the game's screenshots for its Steam page; [] if they can't be written."""
    try:
        return metadata.screenshots(client, rom_id, rom.get("merged_screenshots"))
    except OSError as e:
        decky.logger.warning("Screenshots of rom %s not copied: %s", rom_id, e)
        return []
