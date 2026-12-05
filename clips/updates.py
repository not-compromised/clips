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
HOLD = 300  # seconds an update claim lasts if the updater never opens Clips again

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


def _mark():
    return os.path.join(shorts.STATE, "updating")


def updating():
    """True while an update is going in: commands started then would be stopped by Velopack partway, so
    they don't start. The process that claimed it lets go once Velopack has opened Clips again, or the
    hand-over failed; HOLD only covers an updater that never came back."""
    try:
        return time.time() - os.path.getmtime(_mark()) < HOLD
    except OSError:
        return False


def release():
    try:
        os.remove(_mark())
    except OSError:
        pass


def _claim():
    """One process at a time may put an update in; an old claim nobody let go of is taken over."""
    os.makedirs(shorts.STATE, exist_ok=True)
    if updating():
        return False
    release()
    try:
        fd = os.open(_mark(), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def _others():
    """Other Clips processes: the watcher, a make, another window. If Windows won't list them, assume some."""
    p = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    if p.returncode != 0 or not p.stdout.strip():
        return [["tasklist failed", ""]]
    rows = csv.reader(line for line in p.stdout.splitlines() if line.strip())
    return [r for r in rows if len(r) > 1 and r[0].lower() in ("clips.exe", "clips-cli.exe") and r[1] != str(os.getpid())]


def _hold():
    """Claims the update first, so nothing new starts, then makes sure nothing of Clips is running."""
    if not _claim():
        return False
    if shorts.checking() or _others():
        release()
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
            try:
                m.apply_updates_and_restart(pending)
            finally:
                release()
    except Exception as e:
        shorts.log(f"update could not go in: {e}")


def ready():
    with _lock:
        return _ready.get("version")


def apply():
    """Restart now: "handed" once Velopack's updater has the downloaded release (it puts it in after this
    process exits, then opens Clips), "busy" while anything else of Clips runs, "failed" if the updater
    wouldn't take it, "none" with nothing to apply."""
    with _lock:
        if not _ready or _ready.get("handed"):
            return "none"
        if not _hold():
            return "busy"
        try:
            _ready["manager"].wait_exit_then_apply_updates(_ready["update"], silent=True, restart=True)
        except Exception as e:
            release()
            shorts.log(f"update could not go in: {e}")
            return "failed"
        _ready["handed"] = True
    shorts.log(f"update {_ready['version']} goes in as Clips restarts")
    return "handed"
