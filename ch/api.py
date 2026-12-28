"""Companies House REST API: one paced, read-only client for the other scripts. Standard library only.

Needs CH_API_KEY in the environment or the top-level .env. Names of individual people are never returned by owner().
"""
import base64
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.company-information.service.gov.uk"
MAX_CALLS = 560     # stay under the limit of 600 requests per 5 minutes; rerun later to continue
calls, lock = 0, threading.Lock()


class Budget(Exception):
    pass


def load_key():
    key = os.environ.get("CH_API_KEY", "").strip()
    env = Path(__file__).resolve().parents[1] / ".env"
    if not key and env.exists():
        for line in env.read_text().splitlines():
            if line.strip().startswith("CH_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("\"'")
    return key or sys.exit("CH_API_KEY not found in the environment or .env")


def get(path, key):
    """JSON for a path, or None if the register has nothing there."""
    global calls
    with lock:
        if calls >= MAX_CALLS:
            raise Budget()
        calls += 1
    token = base64.b64encode(f"{key}:".encode()).decode()
    req = urllib.request.Request(API + path, headers={"Authorization": f"Basic {token}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403):
                sys.exit(f"HTTP {e.code}: Companies House rejected the key")
            if e.code == 429:
                raise Budget()
            if attempt == 2:
                raise
        except urllib.error.URLError:
            if attempt == 2:
                raise
        time.sleep(2)


def number(raw):
    """Company number as the register writes it, or '' if it doesn't look like a UK one."""
    s = re.sub(r"\s", "", str(raw or "")).upper()
    if re.fullmatch(r"\d{1,8}", s):
        return s.zfill(8)
    return s if re.fullmatch(r"[A-Z]{2}\d{6}", s) else ""


def owner(item):
    kind = item.get("kind", "")
    if "individual" in kind or "super-secure" in kind:
        return {"kind": "individual"}
    i = item.get("identification") or {}
    return {"kind": "legal person" if "legal-person" in kind else "company", "name": item.get("name", ""),
            "number": number(i.get("registration_number")), "country": i.get("country_registered") or "",
            "legal_form": i.get("legal_form") or "", "from": item.get("notified_on", "")}
