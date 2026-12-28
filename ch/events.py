#!/usr/bin/env python3
"""Dated events for chosen companies, from the Companies House REST API (standard library only).

    python3 ch/events.py <targets.json> <output.jsonl>      # keep both git-ignored

targets.json: {"case name": {"companies": ["01234567", ...], "announced": [{"date", "what", "source"}, ...]}}
Writes one row per event: creation, owners arriving and leaving, loans, and filings. People's names are never stored.
"""
import json
import sys

from api import get, load_key, owner

FILINGS = {"SH01": "Shares issued", "AP01": "Director joined", "TM01": "Director left", "AP03": "Secretary joined",
           "TM02": "Secretary left", "AP04": "Company secretary firm joined", "MA": "New articles (company rules)",
           "RESOLUTIONS": "Shareholder resolution", "AD01": "Registered office moved", "AA01": "Accounting year changed",
           "PSC02": "New company owner filed", "PSC01": "New individual owner filed", "PSC07": "Owner leaving filed",
           "PSC08": "Statement on control filed", "MR01": "Loan filed", "MR04": "Loan repaid filed", "CERTNM": "Name changed"}


def events(number, key):
    p = get(f"/company/{number}", key)
    if p is None:
        return
    who = {"company": p["company_name"], "number": number}
    yield {**who, "date": p["date_of_creation"], "kind": "created", "what": "Company created"}
    for i in (get(f"/company/{number}/persons-with-significant-control?items_per_page=100", key) or {}).get("items", []):
        name = owner(i).get("name", "an individual")
        yield {**who, "date": i.get("notified_on"), "kind": "owner", "what": f"Control started: {name}"}
        if i.get("ceased_on"):
            yield {**who, "date": i["ceased_on"], "kind": "owner", "what": f"Control ended: {name}"}
    for i in (get(f"/company/{number}/persons-with-significant-control-statements", key) or {}).get("items", []):
        yield {**who, "date": i.get("notified_on"), "kind": "owner", "what": "Statement: " + i.get("statement", "").replace("-", " ")}
    for i in (get(f"/company/{number}/charges", key) or {}).get("items", []):
        yield {**who, "date": i.get("created_on") or i.get("delivered_on"), "kind": "loan",
               "what": "Loan secured by: " + ", ".join(x["name"] for x in i.get("persons_entitled", []))}
    start, total = 0, 1
    while start < min(total, 500):
        page = get(f"/company/{number}/filing-history?items_per_page=100&start_index={start}", key) or {}
        total, start = page.get("total_count", 0), start + 100
        for i in page.get("items", []):
            if i.get("type") in FILINGS:
                yield {**who, "date": i.get("action_date") or i["date"], "filed": i["date"], "kind": "filing", "what": FILINGS[i["type"]]}


def main(targets, out):
    key = load_key()
    with open(targets) as f:
        cases = json.load(f)
    n = 0
    with open(out, "w") as f:
        for case, t in cases.items():
            rows = [{"company": "(public news)", "number": "", "date": a["date"], "kind": "news", "what": a["what"], "source": a["source"]}
                    for a in t.get("announced", [])]
            for number in t["companies"]:
                rows += events(number, key)
            for r in rows:
                f.write(json.dumps({"case": case, **r}, ensure_ascii=False) + "\n")
            n += len(rows)
    print(f"{n} events for {len(cases)} cases")


if __name__ == "__main__":
    main(*sys.argv[1:3]) if len(sys.argv) == 3 else sys.exit(__doc__)
