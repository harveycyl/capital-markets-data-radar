"""One flat row per data/AI ad, for exploring in a notebook. No ad text, so no recruiters' contact details.

    PYTHONPATH=src python3 -m radar.export <output.jsonl>          # keep the output git-ignored

Reads the newest saved details of every ad ever collected, not only the latest run.
"""
import html
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from .extract import extract
from .store import DETAILS

FIELDS = ("job_id", "title", "employer", "location", "posted", "expires", "employment", "segment", "segment_rule", "family",
          "channel", "tools", "knowledge", "sector", "ir35", "rate_min", "rate_max", "url")


def newest(names):
    """{job id: file name}; <id>@<run>.json beats <id>.json, and a later run beats an earlier one."""
    best = {}
    for n in names:
        if n.endswith(".json") and not n.startswith("."):
            job, _, run = n[:-5].partition("@")
            if job not in best or run > best[job][0]:
                best[job] = (run, n)
    return {job: n for job, (_, n) in best.items()}


def main(out):
    files = newest(os.listdir(DETAILS)).values()
    with ThreadPoolExecutor(12) as pool:                     # the folder may sit on a slow network share
        ads = pool.map(lambda n: json.loads((DETAILS / n).read_text())["response"], files)
        rows = [extract({**a, "_hits": []}) for a in ads]
    keep = [r for r in rows if r["relevant"]]
    with open(out, "w") as f:
        for r in keep:
            row = {k: sorted(r[k]) if isinstance(r[k], (set, list, tuple)) else r[k] for k in FIELDS}
            f.write(json.dumps({**row, "title": html.unescape(row["title"]), "employer": html.unescape(row["employer"]).strip()}, ensure_ascii=False) + "\n")
    print(f"{len(rows)} ads read; {len(keep)} data/AI ads written")


if __name__ == "__main__":
    main(sys.argv[1]) if len(sys.argv) == 2 else sys.exit(__doc__)
