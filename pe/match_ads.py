#!/usr/bin/env python3
"""Match employers named in job ads to UK company numbers, by exact name (Companies House REST API).

    python3 pe/match_ads.py <ads.jsonl> <output.jsonl>      # keep both git-ignored

Only ads posted directly by the employer are used. An exact name can still be the wrong company, so check each match.
"""
import collections
import json
import re
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ch"))
from api import get, load_key  # noqa: E402

RECRUITER = re.compile(r"recruit|resourc|talent|staffing|search|personnel|consult(ing|ancy) ltd|jobs|careers|employment|appointments|reed\b", re.I)
FILLER = re.compile(r"\b(LIMITED|LTD|LLP|PLC|UK|THE|GROUP|HOLDINGS?|INC|CO)\b")


def core(name):
    """'The Acme Group Ltd.' -> 'ACME'"""
    return re.sub(r"\W", "", FILLER.sub(" ", name.upper().replace("&", " AND ").replace(".", "")))


def main(ads, out):
    key = load_key()
    with open(ads) as f:
        rows = [json.loads(x) for x in f]
    skip_file = Path(__file__).resolve().parent / "private" / "inputs" / "not_employers.txt"     # recruiters the pattern misses
    skip = set(skip_file.read_text().splitlines()) if skip_file.exists() else set()
    count = collections.Counter(r["employer"] for r in rows if r["channel"] == "direct"
                                and not RECRUITER.search(r["employer"]) and r["employer"] not in skip)

    def look(name):
        found = (get("/search/companies?items_per_page=20&q=" + urllib.parse.quote(name), key) or {}).get("items", [])
        return [{"employer": name, "number": i["company_number"], "company": i["title"]} for i in found
                if core(i["title"]) == core(name) and i.get("company_status") != "dissolved"]
    with ThreadPoolExecutor(4) as pool:
        hits = [h for hs in pool.map(look, count) for h in hs]
    with open(out, "w") as f:
        f.writelines(json.dumps(h, ensure_ascii=False) + "\n" for h in hits)
    print(f"{len(count)} employers; {len({h['employer'] for h in hits})} matched to {len(hits)} companies")


if __name__ == "__main__":
    main(*sys.argv[1:3]) if len(sys.argv) == 3 else sys.exit(__doc__)
