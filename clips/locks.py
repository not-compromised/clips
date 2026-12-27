"""Locks between Clips processes: the window, a second window, the watcher and what they start. The system
holds each one, so a process that dies lets go of it, whatever its number is used for next."""
import contextlib
import os
import time


def try_lock(f):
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


def unlock(f):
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


class Held(OSError):
    """Another Clips process has it."""


@contextlib.contextmanager
def only_one(path, wait=10.0):
    """In here one at a time, of every process and thread. Waits up to `wait` seconds, then raises Held.
    The file stays: removing it would let two hold locks on two files of one name."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "a+")
    ends = time.monotonic() + wait
    while not try_lock(f):
        if time.monotonic() >= ends:
            f.close()
            raise Held(f"{os.path.basename(path)} is held by another Clips")
        time.sleep(0.05)
    try:
        yield
    finally:
        unlock(f)


def held(path):
    """Whether someone is in there now."""
    if not os.path.exists(path):
        return False
    try:
        with only_one(path, wait=0.0):
            return False
    except Held:
        return True
