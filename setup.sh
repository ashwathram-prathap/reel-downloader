#!/bin/sh
# Puts yt-dlp in its own folder. Needs python3, and ffmpeg with ffprobe on your PATH.
set -e
HOME_DIR="${REELS_HOME:-$HOME/.local/share/reels}"
command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null || { echo "Install ffmpeg first."; exit 1; }
python3 -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/pip" install --quiet --upgrade yt-dlp
V=$("$HOME_DIR/venv/bin/yt-dlp" --version)
echo "Installed yt-dlp $V."      # its version is its release date
"$HOME_DIR/venv/bin/python" -c 'import sys, datetime as t; y, m, d = map(int, sys.argv[1].split(".")[:3]); sys.exit((t.date.today() - t.date(y, m, d)).days > 180)' "$V" 2>/dev/null ||
  echo "Warning: that yt-dlp is more than six months old and may no longer work. Usually python3 is too old for the current one (which needed Python 3.11 or newer in December 2026): install a newer Python and run ./setup.sh again."
echo "Ready. Try: ./reels --status"
