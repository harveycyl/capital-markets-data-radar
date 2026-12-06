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
ROOT = Path(__file__).resolve().parents[1]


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
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"HTTP {e.code}: API key rejected.")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 ** attempt * 2)
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries:
                time.sleep(2 ** attempt * 2)
                continue
            raise
    raise RuntimeError("unreachable")
