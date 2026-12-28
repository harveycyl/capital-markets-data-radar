#!/bin/bash
# Daily collection: every page of every search, details for new or changed ads.
# Scheduled on the NAS (Docker, see collector/Dockerfile) or locally (launchd); logs go to private/data/logs/ (git-ignored).
# PYTHON overrides the interpreter: the container sets it to python3; the Mac default stays /usr/bin/python3.
set -euo pipefail
PY="${PYTHON:-/usr/bin/python3}"
cd "$(dirname "$0")/.."
if [ ! -e private/data ] && { [ -d data ] || [ -d ../data ]; }; then
  echo "Old layout: move data/ to reed/private/data before running, or every ad would be fetched again." >&2
  exit 1
fi
mkdir -p private/data/logs
log="private/data/logs/fetch-$(date +%Y%m%d-%H%M%S).log"
"$PY" collector/collect.py fetch > "$log" 2>&1
# Refresh the rolling review sheet (private/review/review.xlsx); filled-in rows are kept.
PYTHONPATH=src "$PY" -m radar.review >> "$log" 2>&1
