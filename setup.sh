#!/bin/sh
# Puts yt-dlp in its own folder. Needs python3, and ffmpeg with ffprobe on your PATH.
set -e
HOME_DIR="${REELS_HOME:-$HOME/.local/share/reels}"
command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null || { echo "Install ffmpeg first."; exit 1; }
python3 -m venv "$HOME_DIR/venv"
"$HOME_DIR/venv/bin/pip" install --quiet --upgrade yt-dlp
echo "Ready. Try: ./reels --status"
