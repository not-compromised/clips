"""Updates for the installed Clips: a newer release is downloaded in the background and goes in only
when Clips is closed or restarted from its window, never while something is being made."""
import os
import threading
import time

import shorts

FEED = os.environ.get("CLIPS_UPDATE_FEED") or "https://github.com/not-compromised/clips"
CHECK_EVERY = 6 * 3600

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


def ready():
    with _lock:
        return _ready.get("version")


def apply(restart):
    """Hand the downloaded release to Velopack's updater, which puts it in once this process has exited."""
    with _lock:
        if not _ready or _ready.get("handed"):
            return False
        _ready["handed"] = True
        m, info = _ready["manager"], _ready["update"]
    m.wait_exit_then_apply_updates(info, silent=True, restart=restart)
    shorts.log(f"update {_ready['version']} goes in as Clips closes")
    return True
