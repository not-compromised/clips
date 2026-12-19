#!/usr/bin/env bash
# Installs the Clips server on Ubuntu 24.04 as the user who runs it, and prints the line to paste into
# the Clips window under "Make new shorts on: my server". Safe to run again: it keeps the token, the
# speech models and the shorts, and replaces only what changed. Why: decisions/2026-12-18-clips-server.md.
#
#   tools/server/install.sh                 install, start, self-test, print the line
#   tools/server/install.sh --address URL   use this address in the line; leave Tailscale alone
#   tools/server/install.sh --no-units      no lasting services or timers (a trial); start the service yourself
#
# sudo is used once, only for `tailscale serve`, and it says so first.
set -Eeuo pipefail

PORT=${CLIPS_SERVER_PORT:-8742}
HTTPS_PORT=${CLIPS_SERVER_HTTPS_PORT:-8743}
HOME_DIR=${CLIPS_SERVER_HOME:-$HOME/.local/share/clips-server}
DATA=${CLIPS_DATA:-$HOME/.local/share/clips}
CONFIG=${CLIPS_SERVER_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/clips-server}
UNITS=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
FFMPEG_VERSION=7.0.2
FFMPEG_SHA256=abda8d77ce8309141f83ab8edf0596834087c52467f6badf376a6a2a4c87cf67
FFMPEG_URLS="https://johnvansickle.com/ffmpeg/releases/ffmpeg-$FFMPEG_VERSION-amd64-static.tar.xz https://johnvansickle.com/ffmpeg/old-releases/ffmpeg-$FFMPEG_VERSION-amd64-static.tar.xz"

say() { printf '%s\n' "$*"; }
fail() { printf 'NOT INSTALLED: %s\n' "$*" >&2; exit 1; }

ADDRESS="" UNITS_ON=1 UPDATE=0 LABEL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --address) ADDRESS=${2:?--address needs a URL}; shift 2 ;;
    --no-units) UNITS_ON=0; shift ;;
    --update) UPDATE=1; shift ;;
    --version) LABEL=${2:?--version needs a tag}; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

case "$HOME_DIR$DATA$CONFIG" in *" "*) fail "the server's folders can't have spaces in their names" ;; esac
SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
[ -f "$SRC/clips/server.py" ] || fail "run this from a Clips checkout: $SRC/clips/server.py is missing"

# ---------------------------------------------------------------- what this server needs first
[ "$(uname -s)" = Linux ] || fail "this is for a Linux server"
[ "$(uname -m)" = x86_64 ] || fail "the pinned FFmpeg is for x86-64; this machine is $(uname -m)"
command -v python3.12 >/dev/null || fail "Python 3.12 is missing. On Ubuntu 24.04: sudo apt install python3.12 python3.12-venv"
python3.12 -c 'import ensurepip, venv' 2>/dev/null || fail "Python's venv is missing. On Ubuntu 24.04: sudo apt install python3.12-venv"
for tool in curl tar xz sha256sum git; do
  command -v "$tool" >/dev/null || fail "$tool is missing. On Ubuntu 24.04: sudo apt install curl tar xz-utils coreutils git"
done

# ---------------------------------------------------------------- the code, as one version beside the others
if [ -z "$LABEL" ]; then
  if git -C "$SRC" rev-parse --git-dir >/dev/null 2>&1; then
    LABEL=$(git -C "$SRC" describe --exact-match --tags --match 'v[0-9]*' HEAD 2>/dev/null || true)
    [ -n "$LABEL" ] || LABEL="checkout $(git -C "$SRC" rev-parse --short=12 HEAD)"
  else
    fail "no version: give --version, or run this from a git checkout"
  fi
fi
FOLDER=${LABEL// /-}
case "$FOLDER" in *[!A-Za-z0-9._-]*|"") fail "not a version name: $LABEL" ;; esac
mkdir -p "$HOME_DIR/versions" "$DATA/state" "$DATA/models"
say "Installing Clips $LABEL into $HOME_DIR"
DEST="$HOME_DIR/versions/$FOLDER"
if [ -f "$DEST/.complete" ] && [ "$(cat "$DEST/RELEASE" 2>/dev/null || true)" = "$LABEL" ]; then
  say "Clips $LABEL is already unpacked; keeping it as it is (it may be running)"
else
  rm -rf "$DEST.new"
  mkdir -p "$DEST.new"
  if git -C "$SRC" rev-parse --git-dir >/dev/null 2>&1 && [ "$UPDATE" = 0 ]; then
    git -C "$SRC" archive --format=tar HEAD clips tools/server | tar -x -C "$DEST.new"
  else
    cp -a "$SRC/clips" "$DEST.new/clips"
    mkdir -p "$DEST.new/tools"
    cp -a "$SRC/tools/server" "$DEST.new/tools/server"
    rm -rf "$DEST.new/clips/.venv" "$DEST.new/clips/state" "$DEST.new/clips/bin"
  fi
  printf '%s\n' "$LABEL" > "$DEST.new/RELEASE"
  rm -rf "$DEST"
  mv "$DEST.new" "$DEST"
fi

# ---------------------------------------------------------------- Python and the engine's pinned packages
# One venv per set of pinned packages, linked from each version, so putting an older version back puts its
# packages back too.
WANT=$(sha256sum "$DEST/clips/requirements.txt" | cut -d' ' -f1)
VENV="$HOME_DIR/venvs/$WANT"
if [ ! -f "$VENV/.complete" ]; then
  say "Installing the engine's packages (pinned in clips/requirements.txt)"
  rm -rf "$VENV"
  mkdir -p "$HOME_DIR/venvs"
  python3.12 -m venv "$VENV"
  "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$DEST/clips/requirements.txt"
  touch "$VENV/.complete"
fi
ln -sfn "../../venvs/$WANT" "$DEST/venv"

# ---------------------------------------------------------------- FFmpeg with libass, pinned by SHA-256
BIN="$HOME_DIR/ffmpeg/$FFMPEG_SHA256"
if [ ! -f "$BIN/.complete" ]; then
  say "Downloading FFmpeg $FFMPEG_VERSION (static build, checked by SHA-256)"
  TMP=$(mktemp -d)
  trap 'rm -rf "$TMP"' EXIT
  got=""
  for url in $FFMPEG_URLS; do
    if curl -fsSL --retry 3 -o "$TMP/ffmpeg.tar.xz" "$url"; then got=1; break; fi
  done
  [ -n "$got" ] || fail "could not download FFmpeg $FFMPEG_VERSION"
  echo "$FFMPEG_SHA256  $TMP/ffmpeg.tar.xz" | sha256sum -c --quiet - || fail "FFmpeg's download did not match its SHA-256"
  tar -xJf "$TMP/ffmpeg.tar.xz" -C "$TMP"
  rm -rf "$BIN"
  mkdir -p "$BIN"
  for exe in ffmpeg ffprobe; do install -m 755 "$TMP/ffmpeg-$FFMPEG_VERSION-amd64-static/$exe" "$BIN/$exe"; done
  install -m 644 "$TMP/ffmpeg-$FFMPEG_VERSION-amd64-static/GPLv3.txt" "$BIN/FFmpeg-LICENSE.txt"
  touch "$BIN/.complete"
fi
ln -sfn "../../ffmpeg/$FFMPEG_SHA256" "$DEST/bin"
touch "$DEST/.complete"

# ---------------------------------------------------------------- the speech models, pinned by revision and size
say "Checking the speech models in $DATA/models (about 4.4 GB the first time)"
CLIPS_DATA="$DATA" "$VENV/bin/python" -I - "$DEST/clips" <<'PY'
import os, sys
sys.path.insert(0, sys.argv[1])
os.environ.setdefault("CLIPS_ROLE", "server")
import server
from huggingface_hub import snapshot_download
for repo, (revision, size) in server.MODELS.items():
    path = server.model_file(repo)
    if os.path.isfile(path) and os.path.getsize(path) == size:
        continue
    print(f"Downloading {repo} at {revision[:12]}", flush=True)
    snapshot_download(repo, revision=revision, cache_dir=server.shorts.MODELS,
                      allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"])
    got = os.path.getsize(path) if os.path.isfile(path) else None
    if got != size:
        sys.exit(f"NOT INSTALLED: {repo} model.bin is {got} bytes, expected {size}")
    refs = os.path.join(server.shorts.MODELS, "models--" + repo.replace("/", "--"), "refs")
    os.makedirs(refs, exist_ok=True)
    if not os.path.exists(os.path.join(refs, "main")):
        with open(os.path.join(refs, "main"), "w") as f:
            f.write(revision)
PY

# ---------------------------------------------------------------- the token the window needs, kept for this user only
mkdir -p "$CONFIG"
chmod 700 "$CONFIG"
if [ ! -s "$CONFIG/token" ]; then
  (umask 077; "$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))' > "$CONFIG/token")
fi
chmod 600 "$CONFIG/token"

# ---------------------------------------------------------------- this version becomes the one that runs
PREVIOUS=$(readlink "$HOME_DIR/current" 2>/dev/null || true)
ln -sfn "versions/$FOLDER" "$HOME_DIR/current.new"
mv -T "$HOME_DIR/current.new" "$HOME_DIR/current"
RUN="$HOME_DIR/current/clips/shorts.py"
PYTHON="$HOME_DIR/current/venv/bin/python"
WATCH_UNIT=""
[ "$UNITS_ON" = 1 ] && WATCH_UNIT=clips-watch.service
ENVIRONMENT="CLIPS_ROLE=server CLIPS_DATA=$DATA CLIPS_SERVER_HOME=$HOME_DIR CLIPS_SERVER_CONFIG=$CONFIG CLIPS_SERVER_PORT=$PORT CLIPS_WATCH_UNIT=$WATCH_UNIT PATH=$HOME_DIR/current/bin:/usr/local/bin:/usr/bin:/bin"

rollback() {
  if [ -n "$PREVIOUS" ] && [ "$PREVIOUS" != "versions/$FOLDER" ]; then
    ln -sfn "$PREVIOUS" "$HOME_DIR/current.new" && mv -T "$HOME_DIR/current.new" "$HOME_DIR/current"
    [ "$UNITS_ON" = 1 ] && systemctl --user restart clips-server.service || true
    say "Put $PREVIOUS back."
  fi
}
trap 'rollback' ERR

# ---------------------------------------------------------------- the service and the timers
if [ "$UNITS_ON" = 1 ]; then
  mkdir -p "$UNITS"
  unit() { printf '%s\n' "$2" > "$UNITS/$1.new"; mv "$UNITS/$1.new" "$UNITS/$1"; }
  unit clips-server.service "[Unit]
Description=Clips server: the PC fetches new shorts from here (127.0.0.1 only)
After=network-online.target

[Service]
Environment=$ENVIRONMENT
ExecStart=$PYTHON -B $RUN server serve
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target"
  unit clips-watch.service "[Unit]
Description=Clips server: check Twitch for new clips and make their first cuts, one at a time

[Service]
Type=oneshot
Environment=$ENVIRONMENT
ExecStart=$PYTHON -B $RUN watch"
  unit clips-watch.timer "[Unit]
Description=Clips server: check Twitch every 15 minutes

[Timer]
OnBootSec=3min
OnUnitInactiveSec=15min

[Install]
WantedBy=timers.target"
  unit clips-update.service "[Unit]
Description=Clips server: put in the newest Clips release, never during a make

[Service]
Type=oneshot
Environment=$ENVIRONMENT
ExecStart=$PYTHON -B $RUN server update"
  unit clips-update.timer "[Unit]
Description=Clips server: look for a new release every 6 hours

[Timer]
OnBootSec=20min
OnUnitActiveSec=6h
RandomizedDelaySec=20min

[Install]
WantedBy=timers.target"
  systemctl --user daemon-reload
  systemctl --user enable --quiet clips-server.service clips-watch.timer clips-update.timer
  systemctl --user restart clips-server.service
  systemctl --user start clips-watch.timer clips-update.timer
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null || true)" != yes ]; then
    loginctl enable-linger "$USER" 2>/dev/null || say "NOTE: the server stops when you log out. To keep it running, run: sudo loginctl enable-linger $USER"
  fi
  for _ in $(seq 1 30); do
    printf 'Authorization: Bearer %s\n' "$(cat "$CONFIG/token")" | curl -fs -o /dev/null -H @- "http://127.0.0.1:$PORT/v1/status" && break
    sleep 1
  done
else
  say "No services or timers were made (--no-units). Start the service yourself with:"
  say "  env $ENVIRONMENT $PYTHON -B $RUN server serve"
fi

# ---------------------------------------------------------------- the self-test: proves the pieces, makes nothing
if [ "$UNITS_ON" = 1 ] || [ "$UPDATE" = 1 ]; then
  say "Self-test:"
  if ! env $ENVIRONMENT "$PYTHON" -B "$RUN" server selftest --address "http://127.0.0.1:$PORT"; then
    rollback
    fail "the self-test failed; see the lines above"
  fi
fi
trap - ERR
# Keep the version that runs and the one before it, and the packages and FFmpeg they use.
if [ "$PREVIOUS" != "versions/$FOLDER" ]; then
  for old in "$HOME_DIR"/versions/*; do
    name="versions/$(basename "$old")"
    [ "$name" = "versions/$FOLDER" ] || [ "$name" = "$PREVIOUS" ] || rm -rf "$old"
  done
fi
for kind in venvs ffmpeg; do
  for old in "$HOME_DIR/$kind"/*; do
    [ -e "$old" ] || continue
    used=""
    for v in "$HOME_DIR"/versions/*; do
      [ "$(readlink -f "$v/venv" 2>/dev/null)" = "$(readlink -f "$old")" ] && used=1
      [ "$(readlink -f "$v/bin" 2>/dev/null)" = "$(readlink -f "$old")" ] && used=1
    done
    [ -n "$used" ] || rm -rf "$old"
  done
done
rm -rf "${HOME_DIR:?}/venv" "${HOME_DIR:?}/bin"
[ "$UPDATE" = 1 ] && exit 0

# ---------------------------------------------------------------- reachable from the PC, on the tailnet only
if [ -z "$ADDRESS" ]; then
  if command -v tailscale >/dev/null && NAME=$(tailscale status --json 2>/dev/null | python3.12 -c 'import json,sys; d=json.load(sys.stdin); assert d["BackendState"] == "Running"; print(d["Self"]["DNSName"].rstrip("."))' 2>/dev/null); then
    ADDRESS="https://$NAME:$HTTPS_PORT"
    if tailscale serve status --json 2>/dev/null | grep -q "127.0.0.1:$PORT"; then
      say "Tailscale already serves the Clips server at $ADDRESS"
    else
      say "Using sudo once, to put the Clips server on your tailnet only (not the internet):"
      say "  sudo tailscale serve --bg --https=$HTTPS_PORT http://127.0.0.1:$PORT"
      sudo tailscale serve --bg --https="$HTTPS_PORT" "http://127.0.0.1:$PORT" >/dev/null || fail "tailscale serve did not work"
    fi
  else
    say "Tailscale isn't running on this server, so the PC can't reach it yet."
    say "Install Tailscale (https://tailscale.com/download/linux), sign in to the same tailnet as the PC, then run this again."
    exit 3
  fi
fi
printf '%s\n' "$ADDRESS" > "$CONFIG/address"
chmod 600 "$CONFIG/address"

say ""
say "Installed Clips $LABEL. Paste this line into the Clips window, under Activity > Make new shorts on > My server:"
say ""
env $ENVIRONMENT "$PYTHON" -B "$RUN" server line
