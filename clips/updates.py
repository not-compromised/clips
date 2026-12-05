"""Updates for the installed Clips: a newer release is downloaded in the background and goes in when
the window next opens, or on Restart now, never while a short is being made or Twitch is being checked."""
import csv
import os
import subprocess
import threading
import time

import shorts

FEED = os.environ.get("CLIPS_UPDATE_FEED") or "https://github.com/not-compromised/clips"
CHECK_EVERY = 6 * 3600
HOLD = 120  # seconds after the update is decided during which no Clips command starts

_lock = threading.Lock()
_ready = {}  # "manager", "update" (the downloaded release) and "version", once one is downloaded


def _manager():
    import velopack
    source = velopack.GithubSource(FEED) if FEED.startswith("https://github.com/") else FEED
    return velopack.UpdateManager(source)


def current():
    try:
        return _manager().get_current_version()
    except Exception:
        return ""


def start():
    if shorts.INSTALLED:
        threading.Thread(target=_watch, daemon=True).start()


def _watch():
    while True:
        try:
            m = _manager()
            pending = m.get_update_pending_restart()
            info = pending or m.check_for_updates()
            if info:
                if not pending:
                    m.download_updates(info)
                version = pending.Version if pending else info.TargetFullRelease.Version
                with _lock:
                    _ready.update(manager=m, update=info, version=version)
                shorts.log(f"update {version} downloaded")
                return
        except Exception as e:
            shorts.log(f"update check failed: {e}")
        time.sleep(CHECK_EVERY)


def updating():
    """True for a couple of minutes after Clips decided to put an update in: commands started then would
    be stopped by Velopack partway, so they don't start."""
    try:
        return time.time() - os.path.getmtime(os.path.join(shorts.STATE, "updating")) < HOLD
    except OSError:
        return False


def _others():
    """Other Clips processes: the watcher, a make, another window."""
    p = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    rows = csv.reader(line for line in p.stdout.splitlines() if line.strip())
    return [r for r in rows if len(r) > 1 and r[0].lower() in ("clips.exe", "clips-cli.exe") and r[1] != str(os.getpid())]


def _hold():
    """Marks the update as going in first, so nothing new starts, then makes sure nothing is running."""
    mark = os.path.join(shorts.STATE, "updating")
    os.makedirs(shorts.STATE, exist_ok=True)
    with open(mark, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    if shorts.checking() or _others():
        os.remove(mark)
        return False
    return True


def apply_waiting(restarted=False):
    """Before the window opens: an update downloaded earlier goes in, and Velopack opens Clips again on it.
    Not when Velopack has just opened it again (a swap that failed would be tried forever), and not while
    anything else of Clips is running: Velopack stops every Clips process when it swaps versions."""
    if not shorts.INSTALLED or restarted:
        return
    try:
        m = _manager()
        pending = m.get_update_pending_restart()
        if pending and _hold():
            shorts.log(f"update {pending.Version} goes in as Clips opens")
            m.apply_updates_and_restart(pending)
    except Exception as e:
        shorts.log(f"update could not go in: {e}")


def ready():
    with _lock:
        return _ready.get("version")


def apply():
    """Restart now: "handed" once Velopack's updater has the downloaded release (it puts it in after this
    process exits, then opens Clips), "busy" while anything else of Clips runs, "none" with nothing to apply."""
    with _lock:
        if not _ready or _ready.get("handed"):
            return "none"
        if not _hold():
            return "busy"
        _ready["handed"] = True
        m, info = _ready["manager"], _ready["update"]
    m.wait_exit_then_apply_updates(info, silent=True, restart=True)
    shorts.log(f"update {_ready['version']} goes in as Clips restarts")
    return "handed"
