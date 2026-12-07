#!/bin/bash
# Daily collection: every page of every search, details for new or changed ads.
# Scheduled locally (launchd); logs go to data/logs/ (git-ignored).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/logs
log="data/logs/fetch-$(date +%Y%m%d-%H%M%S).log"
/usr/bin/python3 collector/collect.py fetch > "$log" 2>&1
# Refresh the rolling review sheet (private/review/review.xlsx); filled-in rows are kept.
PYTHONPATH=src /usr/bin/python3 -m radar.review >> "$log" 2>&1
