"""Minimal Reed Jobseeker API client: basic auth (key as username), exponential backoff. Standard library only."""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Tuple

API = "https://www.reed.co.uk/api/1.0"
ROOT = Path(__file__).resolve().parents[2]   # repo root: .env is shared by all sources
LIMIT_WAIT_S = 300      # wait 5 min when the hourly quota is hit
LIMIT_MAX_WAITS = 15    # give up after 75 min


def load_key() -> str:
    """REED_API_KEY from the environment, else from .env. Never printed or written anywhere."""
    key = os.environ.get("REED_API_KEY", "").strip()
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("REED_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    if not key:
        sys.exit("REED_API_KEY not found. Copy .env.example to .env and add your key.")
    return key


def get(url: str, key: str, retries: int = 5) -> Tuple[int, dict]:
    token = base64.b64encode(f"{key}:".encode()).decode()
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {token}", "User-Agent": "capital-markets-data-radar/0.1"})
    attempt = limit_waits = 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 403 and "request limit" in body.lower():
                # Reed's (unpublished) hourly quota, ~2,000 requests per key per hour. Wait for the window to roll.
                limit_waits += 1
                if limit_waits > LIMIT_MAX_WAITS:
                    raise
                print(f"  hourly request limit reached; waiting {LIMIT_WAIT_S // 60} min ({limit_waits}/{LIMIT_MAX_WAITS})", file=sys.stderr, flush=True)
                time.sleep(LIMIT_WAIT_S)
                continue
            if e.code in (401, 403):
                sys.exit(f"HTTP {e.code}: API key rejected ({body[:120]}).")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 ** attempt * 2); attempt += 1
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries:
                time.sleep(2 ** attempt * 2); attempt += 1
                continue
            raise
