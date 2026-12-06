#!/usr/bin/env python3
"""Collect wide: every page of every query x job type, then details for every new ad.

    python3 collector/collect.py fetch     # searches + details  -> data/raw/search/<run_ts>/, data/raw/details/
    python3 collector/collect.py details   # resume: details for ads in the latest run that are not saved yet

Raw responses are stored untouched with request metadata (no API key). data/ is git-ignored.
"""
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Dict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from radar.extract import extract  # noqa: E402
from radar.store import DETAILS, SEARCH, latest_run, seen_from_run  # noqa: E402
from reed_client import API, get, load_key  # noqa: E402

VERSION = "collector-0.2"
DELAY_S = 2.1   # ~1,700 calls/hour, under Reed's ~2,000/hour per-key limit
JOB_TYPE_PARAM = {"contract": "contract", "part_time": "partTime", "permanent": "permanent"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def now() -> str:
    return dt.datetime.utcnow().strftime("%Y%m%dT%H%M%S")


def fetch_details(key: str, seen: Dict[int, dict], run_ts: str) -> int:
    """Details for every unsaved ad, data/AI-relevant first. Stops after 5 consecutive failures (resume with `details`)."""
    DETAILS.mkdir(parents=True, exist_ok=True)
    todo = sorted((not extract({**v["search"], "_hits": v["hits"]})["relevant"], jid)
                  for jid, v in seen.items() if not (DETAILS / f"{jid}.json").exists())
    print(f"unique ads: {len(seen)}; needing details: {len(todo)}", flush=True)
    calls = fails = 0
    for i, (_, jid) in enumerate(todo, 1):
        url = f"{API}/jobs/{jid}"
        try:
            status, body = get(url, key); calls += 1; fails = 0
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            fails += 1
            print(f"  details {jid}: {e}", file=sys.stderr, flush=True)
            if fails >= 5:
                print("5 consecutive failures: stopping. Run `details` later to resume.", file=sys.stderr)
                break
            continue
        (DETAILS / f"{jid}.json").write_text(json.dumps({"meta": {"run_ts": run_ts, "request_url": url, "http_status": status,
                                                                  "collector_version": VERSION}, "response": body}))
        if i % 100 == 0:
            print(f"  details {i}/{len(todo)}", flush=True)
        time.sleep(DELAY_S)
    return calls


def fetch() -> None:
    key = load_key()
    queries = json.loads((Path(__file__).parent / "queries.json").read_text())["queries"]
    run_ts = now()
    run_dir = SEARCH / run_ts
    run_dir.mkdir(parents=True, exist_ok=True)
    calls = 0
    for q in queries:
        for jt in q["job_types"]:
            skip, page, got, total = 0, 1, 0, 0
            while True:
                params = {"keywords": q["keywords"], JOB_TYPE_PARAM[jt]: "true", "resultsToTake": 100, "resultsToSkip": skip}
                url = f"{API}/search?{urllib.parse.urlencode(params)}"
                status, body = get(url, key); calls += 1
                res = body.get("results") or []
                total = body.get("totalResults") or 0
                got += len(res)
                (run_dir / f"search_{slug(q['keywords'])}_{jt}_p{page:02d}.json").write_text(json.dumps(
                    {"meta": {"run_ts": run_ts, "request_url": url, "http_status": status, "query": q["keywords"],
                              "job_type": jt, "page": page, "collector_version": VERSION}, "response": body}))
                time.sleep(DELAY_S)
                if len(res) < 100 or got >= total:
                    break
                skip += 100; page += 1
            print(f"{q['keywords']!r:32} {jt:10} total={total} fetched={got} pages={page}", flush=True)
    seen = seen_from_run(run_dir)
    calls += fetch_details(key, seen, run_ts)
    print(f"done: {calls} API calls; run {run_ts}", flush=True)


def details() -> None:
    calls = fetch_details(load_key(), seen_from_run(latest_run()), now())
    print(f"done: {calls} API calls")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"fetch": fetch, "details": details}.get(cmd, lambda: sys.exit(__doc__))()
