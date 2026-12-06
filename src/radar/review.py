"""Daily hand-review sample: does the rule's PE / VC / startup call hold up?

    PYTHONPATH=src python3 -m radar.review [--n 100] [--related 60]

Picks ads not reviewed before, newest first:
  * related   - ads the rules tag PE- or VC-linked (checks precision)
  * near_miss - ads tagged 'other' whose text mentions investment-world terms (checks recall)
  * random    - ads tagged 'other' at random (checks recall where we have no hint)
Writes private/review/review-<date>.csv (git-ignored: it holds employer names and links).
Any CSV in private/review/ counts as already reviewed, so the same ad never comes back.
"""
import argparse
import csv
import datetime as dt
import random
import re
from pathlib import Path

from .store import ROOT, load_features, runs, seen_from_run

OUT = ROOT / "private" / "review"
NEAR_MISS = re.compile(r"private equity|venture|\bvc\b|portfolio compan|investee|fund(s)? |\bgp\b|limited partner|\blp\b|"
                       r"buy[- ]and[- ]build|acquisition|\bm&a\b|carve[- ]out|start[- ]?up|scale[- ]?up|series [a-d]\b|"
                       r"seed|founding|backed by|investor", re.I)
COLUMNS = ["bucket", "job_id", "first_seen", "title", "employer", "location", "employment", "url",
           "rule_family", "rule_segment", "rule_id", "sector", "near_miss_terms",
           "your_family", "is_target", "notes"]
FAMILY_HELP = "your_family: pe_firm / pe_portco / pe_jv / vc_firm / vc_startup / other_startup / not_related / unsure"


def reviewed_ids() -> set:
    ids = set()
    for p in OUT.glob("*.csv"):
        with p.open() as f:
            ids |= {int(r["job_id"]) for r in csv.DictReader(f) if r.get("job_id", "").isdigit()}
    return ids


def first_seen() -> dict:
    seen = {}
    for r in runs():
        for jid in seen_from_run(r):
            seen.setdefault(jid, r.name[:8])
    return seen


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--related", type=int, default=60)
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    feats, _ = load_features()
    done, fs = reviewed_ids(), first_seen()
    pool = [f for f in feats if f["job_id"] not in done]
    newest = lambda f: (fs.get(f["job_id"], ""), rng.random())  # noqa: E731

    related = sorted((f for f in pool if f["family"] in ("pe", "vc")), key=newest, reverse=True)[:a.related]
    other = [f for f in pool if f["family"] not in ("pe", "vc")]
    for f in other:
        f["_terms"] = sorted({m.group(0).lower().strip() for m in NEAR_MISS.finditer(f["_text"])})
    n_other = a.n - len(related)
    near = sorted((f for f in other if f["_terms"]), key=newest, reverse=True)[:round(n_other * 0.75)]
    rest = [f for f in other if f not in near]
    rand = rng.sample(rest, min(len(rest), n_other - len(near)))

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"review-{dt.date.today():%Y-%m-%d}.csv"
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for bucket, rows in (("related", related), ("near_miss", near), ("random", rand)):
            for f in rows:
                w.writerow([bucket, f["job_id"], fs.get(f["job_id"], ""), f["title"], f["employer"], f["location"],
                            f["employment"], f["url"], f["family"], f["segment"], f["segment_rule"],
                            ", ".join(f["sector"]), ", ".join(f.get("_terms", [])), "", "", ""])
    print(f"wrote {path}: related {len(related)}, near_miss {len(near)}, random {len(rand)}")
    print(FAMILY_HELP)


if __name__ == "__main__":
    main()
