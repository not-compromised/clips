"""Copy the clip app's data to the other PC, so a dead disk here loses no scores, seen clips or shorts.

The scheduled task "Inviser clips backup" starts it every hour, as the person, through their own
`ssh stream` sign-in, with no window:   Clips.exe backup   (a copy from source: .venv\\Scripts\\pythonw.exe backup.py)
It copies once a day: a run after the day's copy is done stops at once. While the stream is live on
Twitch, or Twitch cannot be asked, it waits for the next hour: the copy reads the stream PC's
recording disk. By hand:                 Clips.exe backup --again   (from source: .venv\\Scripts\\python.exe backup.py --again)

On the other PC, under D:\\Backups\\clips, it keeps:
  state\\<date>.zip     this copy's state folder (seen clips, scores, drops, transcripts, log), one a
                        day, the newest 30;
  shorts to post\\,     every short in those folders of Videos. A short deleted here stays there, and
  uploaded shorts\\     a short remade here replaces its old copy there.
Every file there is read back (SHA-256) on every run and compared with the one here; one that is
missing or not the same is sent again. The last line of state\\backup.log says how the last run went.
The window's browser cache is left out.

How it talks to the other PC (Windows OpenSSH, found 2026-11-28): more than about 4 KB on ssh's
stdin never arrives, and Windows sftp mangles names with [ ] in them. So files go by sftp under plain
numbered names, with a list of their real names, and two fixed short PowerShell scripts on the
other PC list, check and rename them.
"""
import argparse
import base64
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shorts  # noqa: E402

STATE = shorts.STATE  # the installed Clips keeps it in "Clips data", a copy from source beside its code
VIDEOS = os.path.join(os.path.expanduser("~"), "Videos")
FOLDERS = ["shorts to post", "uploaded shorts"]
LEAVE_OUT = {"webview", "thumbs"}  # the window's browser cache and list pictures, rebuilt by themselves
HOST = "stream"                  # the person's own ssh alias for the other PC
DEST = "D:/Backups/clips"
KEEP = 30                        # daily state copies kept on the other PC
LOG = os.path.join(STATE, "backup.log")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
DAY_ZIP = re.compile(r"^\d{4}-\d{2}-\d{2}\.zip$")
SAFE_DEST = re.compile(r"^[A-Za-z]:(/[A-Za-z0-9 _.-]+)+$")
RUN_NAME = re.compile(r"^\d+-\d{6}$")
UNFINISHED = (".part.mp4", ".tmp", ".lock", ".backup-old")  # .backup-old: the other PC's own name for an old copy  # a short or a state file still being written; the next run has it
OPENSSH = r"C:\Windows\System32\OpenSSH"
SSH = os.path.join(OPENSSH, "ssh.exe") if os.path.exists(os.path.join(OPENSSH, "ssh.exe")) else "ssh"
SFTP = os.path.join(OPENSSH, "sftp.exe") if os.path.exists(os.path.join(OPENSSH, "sftp.exe")) else "sftp"
MAX_COMMAND = 8000                # the other PC's cmd.exe takes 8191 characters at most


def zip_state(state, out_path):
    """Zip the state folder, leaving out LEAVE_OUT folders, the backup log and half-written files."""
    def unreadable(e):
        raise RuntimeError(f"could not read {e.filename} ({e.strerror})")
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(state, onerror=unreadable):
            if root == state:
                dirs[:] = [d for d in dirs if d not in LEAVE_OUT]
            for name in files:
                path = os.path.join(root, name)
                if os.path.abspath(path) == os.path.abspath(LOG) or name.endswith(UNFINISHED):
                    continue
                rel = os.path.relpath(path, state)
                for attempt in range(5):
                    try:
                        # Read whole first, so a read that fails halfway never leaves half a file
                        # in the zip.
                        info = zipfile.ZipInfo.from_file(path, rel)
                        with open(path, "rb") as f:
                            data = f.read()
                        z.writestr(info, data, zipfile.ZIP_DEFLATED)
                        break
                    except FileNotFoundError:
                        break  # gone since the folder was read: nothing to keep
                    except OSError as e:
                        # Held open by the app this moment. A copy without it would pass as whole,
                        # so the run fails instead, and the next hour's run tries again.
                        if attempt == 4:
                            raise RuntimeError(f"could not read state/{rel.replace(os.sep, '/')} ({e})")
                        time.sleep(1)


def local_files(videos, folders):
    """{(folder, name): full path} for the shorts folders here."""
    out = {}
    for folder in folders:
        d = os.path.join(videos, folder)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            path = os.path.join(d, name)
            if os.path.isfile(path) and not name.endswith(UNFINISHED):
                out[(folder, name)] = path
    return out


def to_send(local, remote):
    """Files missing on the other PC, or not the same there. local: {key: (size, sha)},
    remote: {key: (size, sha)}. Sorted, so runs are repeatable."""
    return sorted(k for k, v in local.items() if remote.get(k) != v)


def to_prune(names, keep, today_zip):
    """Daily state copies past the newest `keep`, today's always among those kept, even when the
    clock was once ahead. Only names this script makes are ever touched."""
    days = sorted({n for n in names if DAY_ZIP.match(n)} - {today_zip}, reverse=True)
    return days[keep - 1:]


def ps_literal(s):
    return "'" + s.replace("'", "''") + "'"


# The two scripts that run on the other PC. Neither holds a file name: names travel in the list,
# a file, so the scripts stay short enough for a command line however many files there are.
LISTING = r"""
$out = @{ files = @() }
foreach ($sub in $subs) {
  $p = Join-Path $d $sub
  Get-ChildItem -LiteralPath $p -File | Where-Object { $_.Name -notlike '*.backup-old' } | ForEach-Object {
    $out.files += [pscustomobject]@{ folder = $sub; name = $_.Name; size = $_.Length
      sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName).Hash } } }
ConvertTo-Json -InputObject $out -Depth 4 -Compress
"""


def check_script(dest, folders):
    """Make the folders, clear what a run that died more than a day ago left, list and hash all."""
    return _script(dest, folders, r"""
foreach ($sub in $subs + @('incoming')) { New-Item -ItemType Directory -Force -Path (Join-Path $d $sub) | Out-Null }
Get-ChildItem -LiteralPath (Join-Path $d 'incoming') -Directory |
  Where-Object { $_.Name -match '^\d+-\d{6}$' -and $_.LastWriteTime -lt (Get-Date).AddDays(-1) } | Remove-Item -Recurse -Force
foreach ($sub in $subs) {
  Get-ChildItem -LiteralPath (Join-Path $d $sub) -File -Filter '*.backup-old' | ForEach-Object {
    $orig = $_.FullName.Substring(0, $_.FullName.Length - '.backup-old'.Length)
    if (Test-Path -LiteralPath $orig) { Remove-Item -LiteralPath $_.FullName -Force } else { [IO.File]::Move($_.FullName, $orig) } } }
""" + LISTING)


def place_script(dest, folders, run):
    """Put each file sent in this run under its real name, then list and hash all again."""
    assert RUN_NAME.match(run), run
    return _script(dest, folders, f"$in = Join-Path (Join-Path $d 'incoming') {ps_literal(run)}" + r"""
$m = [IO.File]::ReadAllText((Join-Path $in 'list.json'), [Text.Encoding]::UTF8) | ConvertFrom-Json
foreach ($f in $m.files) {
  $from = Join-Path $in $f.sent_as
  if ((Get-FileHash -Algorithm SHA256 -LiteralPath $from).Hash -ne $f.sha) { continue }
  $to = Join-Path (Join-Path $d $f.folder) $f.name
  if (Test-Path -LiteralPath $to) {
    # Windows can fail halfway through a replace with the old copy left under the backup name;
    # check_script puts it back on the next run.
    [IO.File]::Replace($from, $to, "$to.backup-old"); Remove-Item -LiteralPath "$to.backup-old" -Force
  } else { [IO.File]::Move($from, $to) } }
Remove-Item -LiteralPath $in -Recurse -Force
""" + LISTING)


def prune_script(dest, folders, names):
    """Delete old daily state copies, by name, once today's is safely there."""
    for n in names:
        assert DAY_ZIP.match(n), n
    names = list(names)
    while True:  # as many as fit on one command line; the rest go on later days
        body = "\n".join(f"Remove-Item -LiteralPath (Join-Path (Join-Path $d 'state') {ps_literal(n)}) -Force -ErrorAction SilentlyContinue"
                         for n in names)
        script = _script(dest, folders, body + "\n" + LISTING)
        if len(command_for(script)) < MAX_COMMAND or len(names) <= 1:
            return script
        names.pop()


def _script(dest, folders, body):
    assert SAFE_DEST.match(dest), dest
    head = "\n".join([
        "$ErrorActionPreference = 'Stop'",
        "$ProgressPreference = 'SilentlyContinue'",
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8",
        f"$d = {ps_literal(dest.replace('/', chr(92)))}",
        "$subs = @(" + ", ".join(ps_literal(s) for s in ["state"] + list(folders)) + ")",
    ])
    return head + "\n" + body.strip() + "\n"


def parse_remote(text):
    """The listing's JSON: {(folder, name): (size, SHA-256)}."""
    text = text.strip().lstrip("\ufeff")
    start = text.find("{")
    if start < 0:
        raise RuntimeError("the other PC gave no list of its files")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    return {(f["folder"], f["name"]): (int(f["size"]), f["sha"].upper()) for f in data.get("files") or []}


def why(p):
    return (p.stderr or b"").decode("utf-8", "replace").strip()[-300:]


def command_for(script):
    return "powershell -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()


def run_remote(host, script):
    command = command_for(script)
    assert len(command) < MAX_COMMAND, len(command)
    p = subprocess.run([SSH, "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", host, command],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=3600, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"the other PC did not answer ({why(p)})")
    return parse_remote(p.stdout.decode("utf-8", "replace"))


def send(host, dest, run, files, tmp):
    """Send files [(key, local path, SHA-256)] under numbered names, with the list of their real
    names. The other PC puts a file in place only if it arrived whole, and in one step, so a good
    old copy is never lost to a bad new one."""
    out = os.path.join(tmp, "out")
    os.makedirs(out)
    listed = []
    for i, ((folder, name), path, sha) in enumerate(files):
        plain = f"{i:05d}"
        try:
            os.link(path, os.path.join(out, plain))    # no copy when both are on one disk
        except OSError:
            shutil.copyfile(path, os.path.join(out, plain))
        listed.append({"sent_as": plain, "folder": folder, "name": name, "sha": sha})
    with open(os.path.join(out, "list.json"), "w", encoding="utf-8") as f:
        json.dump({"files": listed}, f, ensure_ascii=False)
    there = "/" + dest + "/incoming/" + run
    local = out.replace("\\", "/")
    batch = os.path.join(tmp, "batch.txt")
    with open(batch, "w", encoding="utf-8", newline="\n") as f:
        f.write(f'mkdir "{there}"\n')
        for plain in [x["sent_as"] for x in listed] + ["list.json"]:
            f.write(f'put "{local}/{plain}" "{there}/{plain}"\n')
    p = subprocess.run([SFTP, "-q", "-b", batch, "-o", "BatchMode=yes", host],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=6 * 3600, creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"sending stopped ({why(p)})")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest().upper()


def log(line):
    os.makedirs(STATE, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    old = []
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8", errors="replace") as f:
            old = f.read().splitlines()[-199:]
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n".join(old + [f"{stamp}  {line}"]) + "\n")
    print(line)


def done_today(today):
    """Whether the last run that finished copied, and did so today."""
    if not os.path.exists(LOG):
        return False
    with open(LOG, encoding="utf-8", errors="replace") as f:
        ended = [l for l in f.read().splitlines() if "  BACKED UP  " in l or "  NOT BACKED UP  " in l]
    return bool(ended) and "  NOT BACKED UP  " not in ended[-1] and ended[-1].startswith(today)


@contextlib.contextmanager
def one_at_a_time():
    """True while this run holds the lock. Windows lets it go if the run dies."""
    os.makedirs(STATE, exist_ok=True)
    f = open(os.path.join(STATE, "backup.lock"), "a+")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        yield False
        return
    try:
        yield True
    finally:
        f.close()


def live_now():
    """True while live on Twitch, and when Twitch cannot be asked."""
    try:
        return shorts.is_live()
    except Exception:
        return True


def backup(host, dest, today, run=None):
    run = run or f"{os.getpid()}-{dt.datetime.now():%H%M%S}"
    with tempfile.TemporaryDirectory() as tmp:
        day = today + ".zip"
        zipped = os.path.join(tmp, day)
        zip_state(STATE, zipped)
        paths = local_files(VIDEOS, FOLDERS)
        paths[("state", day)] = zipped
        local = {k: (os.path.getsize(p), sha256(p)) for k, p in paths.items()}

        remote = run_remote(host, check_script(dest, FOLDERS))
        sending = to_send(local, remote)
        if sending:
            send(host, dest, run, [(k, paths[k], local[k][1]) for k in sending], tmp)
            remote = run_remote(host, place_script(dest, FOLDERS, run))
        wrong = to_send(local, remote)
        if wrong:
            raise RuntimeError(f"{len(wrong)} file(s) on the other PC are missing or not the same as here, "
                               f"first {'/'.join(wrong[0])}. The next run sends them again.")
        # Old days go only once today's copy is there and read back the same.
        prune = to_prune([n for f, n in remote if f == "state"], KEEP, day)
        if prune:
            remote = run_remote(host, prune_script(dest, FOLDERS, prune))
        size = sum(s for s, _ in local.values()) / 2**20
        return (f"BACKED UP  {len(local)} files ({size:,.0f} MB) are on {host} in {dest} and read back the same; "
                f"{len(sending)} sent this run")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--to", default=HOST, help="ssh alias of the other PC")
    ap.add_argument("--dest", default=DEST, help="folder on the other PC, like D:/Backups/clips")
    ap.add_argument("--again", action="store_true", help="copy even if today's copy is done, and even while live")
    a = ap.parse_args(argv)
    with one_at_a_time() as mine:
        if not mine:
            print("another backup is running")
            return 0
        return _main(a)


def _main(a):
    today = dt.date.today().isoformat()
    if not a.again and done_today(today):
        print("today's copy is already done")
        return 0
    if not a.again and live_now():
        log("WAITING  live on Twitch, or Twitch could not be asked; the next hour's run tries again")
        return 0
    try:
        log(backup(a.to, a.dest, today))
        return 0
    except Exception as e:  # the log line is the only report the person sees
        log(f"NOT BACKED UP  {e or type(e).__name__}")
        return 1


if __name__ == "__main__":
    if sys.stdout is None:  # pythonw has no console
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    sys.exit(main())
