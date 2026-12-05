"""Updates for the installed Clips: a newer release is downloaded in the background and goes in when
the window next opens, or on Restart now, never while a short is being made or Twitch is being checked."""
import csv
import os
import subprocess
import sys
import threading
import time

import shorts

FEED = os.environ.get("CLIPS_UPDATE_FEED") or "https://github.com/not-compromised/clips"
CHECK_EVERY = 6 * 3600
GRACE = 30  # seconds a claim holds before Velopack's updater has started
ROOT = os.path.dirname(os.path.dirname(sys.executable))  # %LOCALAPPDATA%\Clips when installed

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


def _updater_running():
    """True while Velopack's updater for this install runs: it stops every Clips process before and after
    it swaps versions. If Windows won't say, it counts as running."""
    import ctypes
    from ctypes import wintypes
    mine = os.path.normcase(os.path.join(ROOT, "Update.exe"))
    p = subprocess.run(["tasklist", "/fi", "imagename eq Update.exe", "/fo", "csv", "/nh"],
                       capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    if p.returncode != 0:
        return True
    for row in csv.reader(line for line in p.stdout.splitlines() if line.strip()):
        if len(row) < 2 or not row[1].isdigit():
            continue
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(row[1]))
        if not h:
            return True
        try:
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if not ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return True
            if os.path.normcase(buf.value) == mine:
                return True
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    return False


def updating():
    """True while an update is going in: from the moment a Clips process claims it until Velopack's updater
    has finished. Commands and windows started then would be stopped partway, so they don't start."""
    try:
        age = time.time() - os.path.getmtime(_mark())
    except OSError:
        return False
    return age < GRACE or _updater_running()


def release(owner=None):
    """Lets go of the claim. Clips reopened by Velopack lets go of any; a process backing off only of its own."""
    try:
        if owner is not None:
            with open(_mark(), encoding="utf-8") as f:
                if f.read().strip() != str(owner):
                    return
        os.remove(_mark())
    except OSError:
        pass


def _claim():
    os.makedirs(shorts.STATE, exist_ok=True)
    if updating():
        return False
    with open(_mark(), "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    return True


def _others():
    """Other Clips processes: the watcher, a make, another window. If Windows won't list them, assume some."""
    p = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    if p.returncode != 0 or not p.stdout.strip():
        return [["tasklist failed", ""]]
    rows = csv.reader(line for line in p.stdout.splitlines() if line.strip())
    return [r for r in rows if len(r) > 1 and r[0].lower() in ("clips.exe", "clips-cli.exe") and r[1] != str(os.getpid())]


def _hold():
    """Claims the update first, so nothing new starts, then makes sure nothing of Clips is running. Two
    windows claiming at the same moment each see the other here, and both back off."""
    if not _claim():
        return False
    if shorts.checking() or _others():
        release(os.getpid())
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
                release(os.getpid())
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
            release(os.getpid())
            shorts.log(f"update could not go in: {e}")
            return "failed"
        _ready["handed"] = True
    shorts.log(f"update {_ready['version']} goes in as Clips restarts")
    return "handed"
