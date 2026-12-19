#!/usr/bin/env bash
# Removes the Clips server: its service and timers, the tailnet mapping, its code, Python and FFmpeg,
# and its token. The shorts, the speech models and the server's records stay in the data folder unless
# --remove-data is given: shorts the PC has not fetched yet would be lost with them.
# sudo is used once, only to remove the `tailscale serve` mapping, and it says so first.
set -euo pipefail

PORT=${CLIPS_SERVER_PORT:-8742}
HTTPS_PORT=${CLIPS_SERVER_HTTPS_PORT:-8743}
HOME_DIR=${CLIPS_SERVER_HOME:-$HOME/.local/share/clips-server}
DATA=${CLIPS_DATA:-$HOME/.local/share/clips}
CONFIG=${CLIPS_SERVER_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/clips-server}
UNITS=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
REMOVE_DATA=0
[ "${1:-}" = --remove-data ] && REMOVE_DATA=1

say() { printf '%s\n' "$*"; }

for unit in clips-watch.timer clips-update.timer clips-server.service clips-watch.service clips-update.service; do
  systemctl --user disable --now "$unit" >/dev/null 2>&1 || true
  rm -f "$UNITS/$unit"
done
systemctl --user daemon-reload 2>/dev/null || true
say "Stopped and removed the Clips server's service and timers."

if command -v tailscale >/dev/null && tailscale serve status --json 2>/dev/null | grep -q "127.0.0.1:$PORT"; then
  say "Using sudo once, to take the Clips server off your tailnet:"
  say "  sudo tailscale serve --https=$HTTPS_PORT off"
  sudo tailscale serve --https="$HTTPS_PORT" off >/dev/null || say "That did not work; run it yourself to take it off the tailnet."
fi

rm -rf "$HOME_DIR" "$CONFIG"
say "Removed $HOME_DIR (code, Python, FFmpeg) and $CONFIG (the token: a line pasted before no longer works)."

if [ "$REMOVE_DATA" = 1 ]; then
  rm -rf "$DATA"
  say "Removed $DATA (shorts, speech models, records)."
else
  say "Kept $DATA: its shorts, speech models and records. Run with --remove-data to remove it too."
fi
