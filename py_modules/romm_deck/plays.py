"""Play time: how long each game was played here, kept on this PC and sent to the user's own RomM.

Each game played through RomM Deck becomes one play session (start, end, how long it was really played)
when it closes (see session.py). The session is added to this PC's own totals (played.json: last played and
time played, for the panel and the storage page) and, unless the user turned it off, queued for RomM
(plays-pending.json) and sent with RomM's play session API. RomM then shows the time played, moves the game's
"last played" and marks it as being played, as it does for its own web player.

Nothing goes anywhere but the RomM server the user paired with. A session that can't be sent yet (offline,
RomM down, the token missing the roms.user.write permission) stays queued and goes with the next one. RomM
recognises a session it already has (same game and start time), so sending one twice is harmless.

Time asleep doesn't count: a handheld put to sleep mid-game would otherwise report hours of play. The
kernel's boot-time clock keeps counting through sleep and the monotonic clock doesn't, so the difference
between them grows by exactly the time spent asleep.
"""
import time
from datetime import datetime, timezone

from . import config
from .api import RomMError

MIN_SECONDS = 60     # shorter sessions (a game that didn't start, a quick look) aren't counted
MAX_PENDING = 500    # sessions kept for RomM while it can't be reached (the oldest go first past this)
BATCH = 100          # RomM takes at most 100 sessions per request


def clock():
    """Where the clocks are now: wall time, this boot's id, and the time spent asleep since boot."""
    return {"wall": time.time(), "boot": _boot_id(), "asleep": _asleep()}


def _boot_id():
    """A different value after every restart of the handheld (so a session can't span one)."""
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return ""


def _asleep():
    """Seconds spent asleep since boot (boot-time clock minus monotonic clock); 0 where unknown."""
    try:
        return max(0.0, time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC))
    except (AttributeError, OSError):
        return 0.0


def enabled():
    """Is sending play time to RomM on? (The "Send play time to RomM" switch; on unless turned off.)"""
    return config.load("settings").get("send_play_time", True) is not False


def record(rom_id, started, ended):
    """A game closed: count the session from `started` to `ended` (both from clock()). Returns the seconds
    played, or 0 when it isn't counted: too short, no start known (a session from before 0.6.0), or the
    handheld restarted in between (when the game ended then isn't known)."""
    if not isinstance(started, dict) or not isinstance(ended, dict):
        return 0
    if not started.get("boot") or started.get("boot") != ended.get("boot"):
        config.log.info("Play session of rom %s not counted: the handheld restarted since it started", rom_id)
        return 0
    try:
        span = float(ended["wall"]) - float(started["wall"])
        awake = span - max(0.0, float(ended["asleep"]) - float(started["asleep"]))
    except (KeyError, TypeError, ValueError):
        return 0
    awake = min(awake, span)
    if awake < MIN_SECONDS or span < MIN_SECONDS:
        return 0
    rom_id = str(rom_id)
    with config.editing("played") as played:
        p = played.get(rom_id) if isinstance(played.get(rom_id), dict) else {}
        played[rom_id] = {"last": max(float(ended["wall"]), p.get("last") or 0),
                          "seconds": round((p.get("seconds") or 0) + awake), "sessions": (p.get("sessions") or 0) + 1}
    if enabled():
        with config.editing("plays-pending") as q:
            sessions = q.setdefault("sessions", [])
            sessions.append({"rom_id": rom_id, "start": float(started["wall"]), "end": float(ended["wall"]),
                             "ms": int(awake * 1000)})
            del sessions[:-MAX_PENDING]
    config.log.info("Played rom %s for %d min", rom_id, awake // 60)
    return round(awake)


def played():
    """{rom id: {"last": epoch seconds, "seconds": time played, "sessions": n}} for games played here."""
    return {k: v for k, v in config.load("played").items() if isinstance(v, dict)}


def move(old_id, new_id):
    """Move this PC's play time from one RomM id to another (library.relink)."""
    old_id, new_id = str(old_id), str(new_id)
    with config.editing("played") as p:
        if old_id in p:
            mine, theirs = p.pop(old_id), p.get(new_id) or {}
            p[new_id] = {"last": max(mine.get("last") or 0, theirs.get("last") or 0),
                         "seconds": (mine.get("seconds") or 0) + (theirs.get("seconds") or 0),
                         "sessions": (mine.get("sessions") or 0) + (theirs.get("sessions") or 0)}


def _iso(epoch):
    """An epoch time as RomM reads it (ISO 8601, UTC, whole seconds)."""
    return datetime.fromtimestamp(int(epoch), timezone.utc).isoformat()


def send(client, resolve=None):
    """Send the queued play sessions to RomM. Returns how many RomM took (new or already known).
    RomM unreachable or refusing: they stay queued, and the reason is kept for the panel (status()).
    `resolve`: maps a RomM id to the game's current one (library.resolve), for games RomM moved."""
    if not enabled():
        return 0
    sent = 0
    with config.editing("plays-pending") as q:
        sessions = q.get("sessions") or []
        while sessions:
            batch = sessions[:BATCH]
            entries = []
            for s in batch:
                rid = s.get("rom_id")
                try:
                    rid = int(resolve(rid) if resolve else rid)
                except (TypeError, ValueError):
                    rid = None
                entries.append({"rom_id": rid, "start_time": _iso(s["start"]), "end_time": _iso(s["end"]),
                                "duration_ms": max(0, int(s["ms"]))})
            try:
                r = client.post_json("/api/play-sessions", {"sessions": entries})
            except RomMError as e:
                if e.status in (400, 422):  # RomM can't take this batch as it is: don't retry it forever
                    config.log.warning("RomM refused %d play sessions, dropped: %s", len(batch), e)
                    del sessions[:len(batch)]
                    continue
                q["error"] = ("RomM's token is missing the roms.user.write permission" if e.status == 403
                              else str(e))
                q["sessions"] = sessions
                config.log.info("Play sessions not sent yet (%d waiting): %s", len(sessions), e)
                return sent
            for res in (r or {}).get("results") or []:
                if res.get("status") == "error":
                    config.log.warning("RomM refused a play session: %s", res.get("detail"))
            sent += len(batch)
            del sessions[:len(batch)]
        q["sessions"] = []
        q.pop("error", None)
        q["sent_at"] = time.time()
    if sent:
        config.log.info("Sent %d play session%s to RomM", sent, "s" if sent != 1 else "")
    return sent


def status():
    """For the panel: sessions waiting for RomM, why the last try failed (if it did), when one last went."""
    q = config.load("plays-pending")
    return {"waiting": len(q.get("sessions") or []), "error": q.get("error") or "", "sent_at": q.get("sent_at") or 0}


def try_send(timeout=None):
    """send() with the paired RomM, never raising (for the launcher and the plugin's background work)."""
    if not enabled() or not (config.load("plays-pending").get("sessions")):
        return 0
    try:
        from .api import RomM
        from . import library
        client = RomM.from_settings()
        client.timeout = timeout or client.timeout
        return send(client, library.resolve)
    except Exception:
        config.log.exception("Sending play sessions failed")
        return 0
