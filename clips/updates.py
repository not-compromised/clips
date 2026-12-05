"""Updates for the installed Clips: a newer release is downloaded in the background and goes in when
the window next opens, or on Restart now, never while a short is being made or Twitch is being checked."""
import csv
import os
import re
import subprocess
import sys
import threading
import time

import shorts

FEED = os.environ.get("CLIPS_UPDATE_FEED") or "https://github.com/not-compromised/clips"
CHECK_EVERY = 6 * 3600
ROOT = os.path.dirname(os.path.dirname(sys.executable))  # %LOCALAPPDATA%\Clips when installed

_lock = threading.Lock()
_ready = {}  # "manager", "update" (the downloaded release) and "version", once one is downloaded
_claimed = None  # updating.lock, open and locked, while this process puts an update in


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


def velopack_verb(command_line):
    """What Velopack's Update.exe was started to do, from its command line: "apply" swaps versions and stops
    every Clips process; "patch" only rebuilds a downloaded update from its deltas, beside a running Clips."""
    m = re.match(r'\s*(?:"[^"]*"|\S+)\s+(\S+)', command_line or "")
    return m.group(1).lower() if m else ""


def _command_line(handle):
    """A process's command line (Windows 8.1 and later), or None if Windows won't say."""
    import ctypes
    ntdll, size = ctypes.windll.ntdll, ctypes.c_ulong(0)
    ntdll.NtQueryInformationProcess(handle, 60, None, 0, ctypes.byref(size))  # 60: ProcessCommandLineInformation
    if not size.value:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if ntdll.NtQueryInformationProcess(handle, 60, buf, size, ctypes.byref(size)) != 0:
        return None
    length = int.from_bytes(buf.raw[:2], "little")  # a UNICODE_STRING whose text follows it in buf
    pointer = ctypes.c_void_p.from_buffer(buf, ctypes.sizeof(ctypes.c_void_p)).value
    return ctypes.wstring_at(pointer, length // 2) if pointer else ""


def _updater_running():
    """True while Velopack's updater for this install runs: it stops every Clips process before and after
    it swaps versions. A download that rebuilds an update from deltas runs it as "patch", which stops
    nothing. If Windows won't say, it counts as running."""
    import ctypes
    from ctypes import wintypes
    mine = os.path.normcase(os.path.join(ROOT, "Update.exe"))
    p = subprocess.run(["tasklist", "/fi", "imagename eq Update.exe", "/fo", "csv", "/nh"],
                       capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    if p.returncode != 0:
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for row in csv.reader(line for line in p.stdout.splitlines() if line.strip()):
        if len(row) < 2 or not row[1].isdigit():
            continue
        h = kernel32.OpenProcess(0x1100, False, int(row[1]))  # query limited information, synchronize
        if not h:
            if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: it has gone since tasklist
                continue
            return True
        try:
            if kernel32.WaitForSingleObject(h, 0) == 0:  # it has exited since tasklist
                continue
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if not kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return True
            if os.path.normcase(buf.value) == mine and velopack_verb(_command_line(h)) != "patch":
                # a patch that ends while its command line is read counts as gone, not as an update
                if kernel32.WaitForSingleObject(h, 0) != 0:
                    return True
        finally:
            kernel32.CloseHandle(h)
    return False


def _lock_file():
    os.makedirs(shorts.STATE, exist_ok=True)
    return open(os.path.join(shorts.STATE, "updating.lock"), "a+")


def _try_lock(f):
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f):
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        pass
    f.close()


def _claim():
    """One process at a time decides on an update, holding updating.lock from then until it exits; Windows
    lets go of it if the process dies."""
    global _claimed
    if _claimed:
        return False
    f = _lock_file()
    if not _try_lock(f):
        f.close()
        return False
    _claimed = f
    return True


def _let_go():
    global _claimed
    if _claimed:
        _unlock(_claimed)
        _claimed = None


def updating():
    """True while an update is going in: while another Clips process holds the claim (it starts Velopack's
    updater before it exits), and while that updater runs. Commands and windows started then would be
    stopped partway, so they don't start."""
    if not _claimed and not _lock_free():
        return True
    return shorts.INSTALLED and _updater_running()


def _lock_free():
    """Another start looking at the lock holds it for a moment; a claim holds it for seconds."""
    for _ in range(5):
        f = _lock_file()
        if _try_lock(f):
            _unlock(f)
            return True
        f.close()
        time.sleep(0.2)
    return False


def _others():
    """Other Clips processes: the watcher, a make, another window. If Windows won't list them, assume some."""
    p = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=shorts.NO_WINDOW)
    if p.returncode != 0 or not p.stdout.strip():
        return [["tasklist failed", ""]]
    rows = csv.reader(line for line in p.stdout.splitlines() if line.strip())
    return [r for r in rows if len(r) > 1 and r[0].lower() in ("clips.exe", "clips-cli.exe") and r[1] != str(os.getpid())]


def _hold():
    """Claims the update first, so nothing new starts, then makes sure nothing of Clips is running: anything
    started before the claim is in the process list, anything after it sees the claim and doesn't start."""
    if not _claim():
        return False
    try:
        busy = shorts.checking() or _others() or (shorts.INSTALLED and _updater_running())
    except Exception:
        _let_go()
        raise
    if busy:
        _let_go()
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
                _let_go()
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
            _let_go()
            shorts.log(f"update could not go in: {e}")
            return "failed"
        _ready["handed"] = True
    shorts.log(f"update {_ready['version']} goes in as Clips restarts")
    return "handed"
