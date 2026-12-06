"""Aggregate market tables as markdown.

    python3 -m radar.market_shape                 # public: no employer or agency names -> findings/
    python3 -m radar.market_shape --named --out X # private: names included

Public output contains counts, shares and medians only: no ad text, titles, links or company names.
"""
import argparse
import datetime as dt
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .rules import load
from .store import ROOT, latest_run, load_features

FAMILIES = [("pe", "PE-linked"), ("vc", "VC-linked"), ("other", "Other")]
EMPLOYMENT = ["contract", "part_time", "permanent", "unknown"]


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}%" if d else "–"


def median(xs: List[float]) -> Optional[float]:
    xs = sorted(x for x in xs if x)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def esc(s) -> str:
    return str(s).replace("|", "/").replace("\n", " ")


def low(n: int) -> str:
    return " ⚠" if n < 10 else ""


def render(feats: List[dict], qstats: List[dict], named: bool, run_name: str) -> str:
    R = load()
    det = [f for f in feats if f["has_details"]]
    by = {k: [f for f in det if f["family"] == k] for k, _ in FAMILIES}
    L: List[str] = []
    w = L.append
    w(f"# Market shape snapshot: run {run_name}\n")
    w(f"Source: Reed Jobseeker API, every page of {len(qstats)} query × job-type searches (UK-wide). "
      f"Rules {R['version']} (deterministic regex, not yet validated against hand labels). "
      "⚠ = fewer than 10 ads, read as indicative only.\n")

    w("## 1. Volume\n")
    w(f"- **{len(feats)}** unique ads; full details for **{len(det)}**; **{sum(f['relevant'] for f in det)}** are data/AI roles.")
    for k, name in FAMILIES:
        g = by[k]
        segs = ", ".join(f"{s} {n}" for s, n in sorted(Counter(f["segment"] for f in g).items()))
        w(f"- **{name}:** {len(g)} ({pct(len(g), len(det))}); {segs or '–'}")
    w("")
    w("| Family | Data/AI roles | Other roles | " + " | ".join(EMPLOYMENT) + " | Total |")
    w("|---|---|---|" + "---|" * len(EMPLOYMENT) + "---|")
    for k, name in FAMILIES:
        g = by[k]
        w(f"| {name} | {sum(f['relevant'] for f in g)} | {sum(not f['relevant'] for f in g)} | "
          + " | ".join(str(sum(f["employment"] == e for f in g)) for e in EMPLOYMENT) + f" | {len(g)} |")
    w("")

    def share(title: str, key: str, names: List[str], subset: Callable[[dict], bool] = lambda f: True) -> None:
        groups = {k: [f for f in by[k] if subset(f)] for k, _ in FAMILIES}
        w(f"### {title}\n")
        w("| | " + " | ".join(f"{n} (n={len(groups[k])}){low(len(groups[k]))}" for k, n in FAMILIES) + " |")
        w("|---|" + "---|" * len(FAMILIES))
        for x in sorted(names, key=lambda x: -sum(x in f[key] for g in groups.values() for f in g)):
            tot = sum(x in f[key] for g in groups.values() for f in g)
            if tot:
                w(f"| {x} | " + " | ".join(f"{sum(x in f[key] for f in groups[k])} ({pct(sum(x in f[key] for f in groups[k]), len(groups[k]))})"
                                          for k, _ in FAMILIES) + " |")
        w("")

    w("## 2. What the work is about\n")
    share("Sector", "sector", list(R["sector"]))
    share("PE value-creation moments (Track A flags)", "niche", list(R["niche"]))
    share("Product / startup engineering signals (Track B flags)", "track_b", list(R["track_b"]))
    w("## 3. What it asks for (data/AI roles only)\n")
    share("Tools", "tools", list(R["tools"]), lambda f: f["relevant"])
    share("Domain and practice knowledge", "knowledge", list(R["knowledge"]), lambda f: f["relevant"])

    w("## 4. Terms of engagement\n")
    w("| Family | Contract ads | Day rate stated | Median day rate | Outside IR35 | Inside IR35 | IR35 not stated | Working days stated | Permanent with salary | Median salary |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for k, name in FAMILIES:
        con = [f for f in by[k] if f["employment"] in ("contract", "part_time")]
        rates = [((f["rate_min"] or 0) + (f["rate_max"] or f["rate_min"] or 0)) / 2 for f in con if f["rate_min"]]
        sal = [f["salary_year"] for f in by[k] if f["employment"] == "permanent" and f["salary_year"]]
        mr, ms = median(rates), median(sal)
        w(f"| {name} | {len(con)}{low(len(con))} | {pct(len(rates), len(con))} | {'£%.0f' % mr if mr else '–'}{low(len(rates)) if mr else ''} | "
          f"{pct(sum(f['ir35'] == 'outside' for f in con), len(con))} | {pct(sum(f['ir35'] == 'inside' for f in con), len(con))} | "
          f"{pct(sum(f['ir35'] == 'not_stated' for f in con), len(con))} | {pct(sum(f['working_days'] is not None for f in con), len(con))} | "
          f"{len(sal)} | {'£{:,.0f}'.format(ms) if ms else '–'}{low(len(sal)) if ms else ''} |")
    w("\nDay rate = midpoint of the stated range (text, or the API salary when Reed marks it per day). Salaries use Reed's yearly fields.\n")

    w("## 5. Channel: who posts the ads\n")
    for k, name in FAMILIES[:2]:
        g = by[k]
        ag = Counter(f["employer"] for f in g if f["channel"] == "agency")
        di = Counter(f["employer"] for f in g if f["channel"] == "direct")
        top5 = sum(n for _, n in ag.most_common(5))
        w(f"**{name}** (n={len(g)}{low(len(g))}): agency {pct(sum(ag.values()), len(g))}, direct {pct(sum(di.values()), len(g))}; "
          f"{len(ag)} distinct agencies, top 5 post {pct(top5, sum(ag.values()))} of agency ads; client hidden in {pct(sum(f['hidden_client'] for f in g), len(g))}.\n")
        if named:
            w("| Direct employer | Ads | | Agency | Ads |\n|---|---|---|---|---|")
            d, a = di.most_common(20), ag.most_common(20)
            for i in range(max(len(d), len(a))):
                dn, dc = d[i] if i < len(d) else ("", "")
                an, ac = a[i] if i < len(a) else ("", "")
                w(f"| {esc(dn)} | {dc} | | {esc(an)} | {ac} |")
            w("")

    w("## 6. Search coverage\n")
    w("| Query | Job type | Total results | Fetched |\n|---|---|---|---|")
    for q in sorted(qstats, key=lambda q: (q["query"], q["job_type"])):
        w(f"| {q['query']} | {q['job_type']} | {q['total']} | {len(q['ids'])} |")
    w("\nCaveats: one snapshot; Reed under-represents startups, so VC figures are a lower bound; "
      "the same role posted by several agencies counts more than once; rules have known false positives (see docs/method.md).")
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--named", action="store_true", help="include employer and agency names (private use only)")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    run = latest_run()
    feats, qstats = load_features(run)
    out = a.out or ROOT / "findings" / f"{dt.date.today():%Y-%m}-snapshot.md"
    if a.named and (ROOT / "findings").resolve() in out.resolve().parents:
        raise SystemExit("Refusing to write a named report into findings/ (public).")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(feats, qstats, a.named, run.name))
    print(f"wrote {out} ({len(feats)} ads)")


if __name__ == "__main__":
    main()
