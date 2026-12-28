"""Read saved raw Reed responses (private/data/raw/) into merged ads. Raw data is never committed."""
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .extract import extract

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("RADAR_DATA", ROOT / "private" / "data"))
RAW = DATA / "raw"
SEARCH = RAW / "search"
DETAILS = RAW / "details"


def runs() -> List[Path]:
    return sorted(d for d in SEARCH.iterdir() if d.is_dir()) if SEARCH.exists() else []


def latest_run() -> Path:
    r = runs()
    if not r:
        raise SystemExit("No saved searches in private/data/raw/search/. Run `python3 collector/collect.py fetch` first.")
    return r[-1]


def latest_detail(job_id: int) -> Optional[Path]:
    """Newest saved details for an ad: <id>@<run_ts>.json versions win over the first <id>.json."""
    versions = sorted(DETAILS.glob(f"{job_id}@*.json"))
    if versions:
        return versions[-1]
    p = DETAILS / f"{job_id}.json"
    return p if p.exists() else None


def seen_from_run(run_dir: Path) -> Dict[int, dict]:
    """{job_id: {"search": payload, "hits": [[query, job_type], ...]}} for one run."""
    seen: Dict[int, dict] = {}
    for p in sorted(run_dir.glob("search_*.json")):
        d = json.loads(p.read_text()); m = d["meta"]
        for r in d["response"].get("results") or []:
            if r.get("jobId") is None:
                continue
            h = seen.setdefault(r["jobId"], {"search": r, "hits": []})["hits"]
            if [m["query"], m["job_type"]] not in h:
                h.append([m["query"], m["job_type"]])
    return seen


def load_features(run_dir: Optional[Path] = None) -> Tuple[List[dict], List[dict]]:
    """(features per unique ad, per-query stats) for a run (default: latest)."""
    run_dir = run_dir or latest_run()
    qs: Dict[Tuple[str, str], dict] = {}
    for p in sorted(run_dir.glob("search_*.json")):
        d = json.loads(p.read_text()); m = d["meta"]
        q = qs.setdefault((m["query"], m["job_type"]), {"query": m["query"], "job_type": m["job_type"],
                                                        "total": d["response"].get("totalResults"), "ids": []})
        q["ids"] += [r.get("jobId") for r in d["response"].get("results") or []]
    feats = []
    for jid, v in seen_from_run(run_dir).items():
        a = {**v["search"], "_hits": v["hits"]}
        p = latest_detail(jid)
        if p is not None:
            det = json.loads(p.read_text())["response"]
            a.update({k: x for k, x in det.items() if x not in (None, "")}); a["_has_details"] = True
        feats.append(extract(a))
    return feats, list(qs.values())
