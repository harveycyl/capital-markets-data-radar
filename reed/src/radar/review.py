"""Rolling hand-review sheet: does the rule's PE / VC / startup call hold up?

    PYTHONPATH=src python3 -m radar.review [--n 100] [--related 60] [--all-roles]   # refresh
    PYTHONPATH=src python3 -m radar.review --close-week                             # after the weekly review

One sheet, private/review/review.xlsx (+ review.csv), refreshed from the latest run (daily.sh does this after
each fetch). Rows with anything filled in (your_family / is_target / notes, read from the .xlsx) are kept;
the rest are resampled. Buckets, newest first, ads not reviewed before:
  * fde       - ads from the 'forward deployed engineer' search whose text mentions data, FDE titles first
                (any role, not only data/AI); on top of --n
  * related   - data/AI ads the rules tag PE- or VC-linked (checks precision)
  * near_miss - data/AI ads tagged 'other' whose text mentions investment-world terms (checks recall)
  * random    - data/AI ads tagged 'other' at random (checks recall where we have no hint)
--close-week archives the sheet as review-week-<date>.csv/.xlsx; its ads then count as reviewed and never come
back. Every CSV in private/review/ except review.csv counts as reviewed. All files here are git-ignored: they hold
employer names and links.
"""
import argparse
import csv
import datetime as dt
import random
import re
from pathlib import Path

from .store import ROOT, load_features, runs, seen_from_run

OUT = ROOT / "private" / "review"
SHEET = OUT / "review.xlsx"
FDE_QUERY = "forward deployed engineer"
FDE_TITLE = re.compile(r"forward[- ]deployed", re.I)
DATA = re.compile(r"\bdata\b", re.I)
NEAR_MISS = re.compile(r"private equity|venture|\bvc\b|portfolio compan|investee|fund(s)? |\bgp\b|limited partner|\blp\b|"
                       r"buy[- ]and[- ]build|acquisition|\bm&a\b|carve[- ]out|start[- ]?up|scale[- ]?up|series [a-d]\b|"
                       r"seed|founding|backed by|investor", re.I)
COLUMNS = ["bucket", "job_id", "first_seen", "title", "employer", "location", "employment", "url",
           "rule_family", "rule_segment", "rule_id", "sector", "near_miss_terms",
           "your_family", "is_target", "notes"]
FAMILIES = ["pe_firm", "pe_portco", "pe_jv", "vc_firm", "vc_startup", "other_startup", "not_related", "unsure"]
TARGET = ["Y", "N", "maybe"]
FAMILY_HELP = "your_family: " + " / ".join(FAMILIES)


def reviewed_ids() -> set:
    ids = set()
    for p in OUT.glob("*.csv"):
        if p.name == SHEET.with_suffix(".csv").name:
            continue
        with p.open() as f:
            ids |= {int(r["job_id"]) for r in csv.DictReader(f) if r.get("job_id", "").isdigit()}
    return ids


def first_seen() -> dict:
    seen = {}
    for r in runs():
        for jid in seen_from_run(r):
            seen.setdefault(jid, r.name[:8])
    return seen


def kept_rows() -> list:
    """Rows of the current sheet with anything filled in, as lists in COLUMNS order."""
    if not SHEET.exists():
        return []
    from openpyxl import load_workbook
    ws = load_workbook(SHEET).active
    head = [c.value for c in ws[1]]
    keep = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        r = {h: ("" if v is None else v) for h, v in zip(head, row)}
        if any(str(r.get(c, "")).strip() for c in ("your_family", "is_target", "notes")):
            keep.append([r.get(c, "") for c in COLUMNS])
    return keep


def close_week() -> None:
    if not SHEET.exists():
        raise SystemExit(f"no {SHEET} to close")
    stamp = f"review-week-{dt.date.today():%Y-%m-%d}"
    for ext in (".csv", ".xlsx"):
        SHEET.with_suffix(ext).rename(OUT / (stamp + ext))
    print(f"archived as {stamp}.csv/.xlsx; next refresh starts a new sheet")


def write_xlsx(path: Path, rows: list) -> None:
    """Same rows as the CSV, with dropdowns on the review columns; Google Sheets keeps them on conversion."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Review"
    ws.append(COLUMNS)
    for r in rows:
        ws.append([str(x) if i == 1 else x for i, x in enumerate(r)])  # job_id as text, never a number
    for c in ws[1]:
        c.font = Font(bold=True)
    for (c,) in ws.iter_rows(min_row=2, min_col=COLUMNS.index("url") + 1, max_col=COLUMNS.index("url") + 1):
        if c.value:
            c.hyperlink = c.value
            c.font = Font(color="0563C1", underline="single")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    last = len(rows) + 1
    for col, opts in (("your_family", FAMILIES), ("is_target", TARGET)):
        letter = get_column_letter(COLUMNS.index(col) + 1)
        dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True, showErrorMessage=True)
        dv.add(f"{letter}2:{letter}{last}")
        ws.add_data_validation(dv)
    widths = {"title": 50, "employer": 25, "url": 30, "near_miss_terms": 25, "your_family": 16, "notes": 40}
    for i, col in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(col, 12)
    wb.save(path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--related", type=int, default=60)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--all-roles", action="store_true", help="include non data/AI roles")
    ap.add_argument("--close-week", action="store_true", help="archive the sheet after the weekly review")
    a = ap.parse_args()
    if a.close_week:
        return close_week()
    rng = random.Random(a.seed)
    feats, _ = load_features()
    kept = kept_rows()
    done, fs = reviewed_ids() | {int(r[1]) for r in kept if str(r[1]).isdigit()}, first_seen()
    newest = lambda f: (fs.get(f["job_id"], ""), rng.random())  # noqa: E731

    fde = [f for f in feats if f["job_id"] not in done and FDE_QUERY in f["hits"] and DATA.search(f["_text"])]
    fde.sort(key=lambda f: (bool(FDE_TITLE.search(f["title"])), newest(f)), reverse=True)
    done |= {f["job_id"] for f in fde}
    pool = [f for f in feats if f["job_id"] not in done and (a.all_roles or f["relevant"])]

    related = sorted((f for f in pool if f["family"] in ("pe", "vc")), key=newest, reverse=True)[:a.related]
    other = [f for f in pool if f["family"] not in ("pe", "vc")]
    for f in other:
        f["_terms"] = sorted({m.group(0).lower().strip() for m in NEAR_MISS.finditer(f["_text"])})
    n_other = a.n - len(related)
    near = sorted((f for f in other if f["_terms"]), key=newest, reverse=True)[:round(n_other * 0.75)]
    rest = [f for f in other if f not in near]
    rand = rng.sample(rest, min(len(rest), n_other - len(near)))

    OUT.mkdir(parents=True, exist_ok=True)
    path = SHEET.with_suffix(".csv")
    rows = kept + [[bucket, f["job_id"], fs.get(f["job_id"], ""), f["title"], f["employer"], f["location"],
             f["employment"], f["url"], f["family"], f["segment"], f["segment_rule"],
             ", ".join(f["sector"]), ", ".join(f.get("_terms", [])), "", "", ""]
            for bucket, fs_ in (("fde", fde), ("related", related), ("near_miss", near), ("random", rand))
            for f in fs_]
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        w.writerows(rows)
    write_xlsx(path.with_suffix(".xlsx"), rows)
    print(f"wrote {path} (+ .xlsx): kept {len(kept)} filled-in, fde {len(fde)}, related {len(related)}, "
          f"near_miss {len(near)}, random {len(rand)}")
    print(FAMILY_HELP)


if __name__ == "__main__":
    main()
