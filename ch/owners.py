#!/usr/bin/env python3
"""Follow company ownership up or down the Companies House register. Standard library only.

    python3 ch/owners.py up <filtered_register.jsonl.gz> <output_folder>    # who is behind each Bidco (REST API)
    python3 ch/owners.py down <register_folder> <company_number> ...        # everything a company controls (local files)

`up` writes to the output folder (keep it git-ignored):
    companies.json   one entry per company looked up; also the cache, so a rerun continues where it stopped
    chains.json      one entry per ownership record: the company, its Bidco and every owner above it
    bidco_chains.jsonl   one flat row per Bidco, top owner first: the file the notebook reads
Names of individual people are never stored: they are recorded only as "individual".
"""
import gzip
import json
import re
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import api
from api import Budget, get, load_key, number, owner

MAX_LEVELS = 8


def look_up(num, key):
    p = get(f"/company/{num}", key)
    if p is None:
        return {"found": False, "owners": [], "statements": []}
    psc = get(f"/company/{num}/persons-with-significant-control?items_per_page=100", key) or {}
    said = {} if psc.get("items") else (get(f"/company/{num}/persons-with-significant-control-statements", key) or {})
    return {"found": True, "name": p.get("company_name"), "status": p.get("company_status"), "type": p.get("type"),
            "created": p.get("date_of_creation"), "sic": p.get("sic_codes") or [],
            "has_charges": p.get("has_charges"),
            "owners": [owner(i) for i in psc.get("items", []) if not (i.get("ceased_on") or i.get("ceased"))],
            "statements": [i.get("statement") for i in said.get("items", []) if not i.get("ceased_on")]}


def by_name(name, key):
    want = re.sub(r"\W", "", name).upper()
    found = get("/search/companies?items_per_page=10&q=" + urllib.parse.quote(name), key) or {}
    hits = [i["company_number"] for i in found.get("items", []) if re.sub(r"\W", "", i.get("title", "")).upper() == want]
    return hits[0] if len(hits) == 1 else ""


def paths(owners, below=()):
    for o in owners:
        here = below + (o,)
        if o["above"]:
            yield from paths(o["above"], here)
        else:
            yield here


def flat(same, seen):
    r, c = same[0], seen.get(same[0]["number"], {})
    ways = [[o.get("name") or "individual" for o in p] for p in paths(r["owners"])]
    return {"bidco": r["bidco"], "bidco_number": r["number"], "bidco_status": c.get("status"),
            "bidco_created": c.get("created"), "controls": [x["company"] for x in same],
            "control_from": min(x["from"] for x in same),
            "owner_names": sorted({n for w in ways for n in w}),
            "top_owners": sorted({w[-1] for w in ways}),
            "chain": " || ".join(dict.fromkeys(" > ".join(reversed(w)) for w in ways))}


def up(src, out):
    key, out = load_key(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cache_file = out / "companies.json"
    seen = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    if get("/company/00000006", key) is None:
        sys.exit("test request returned nothing")
    print("key works", flush=True)
    records = []
    with gzip.open(src, "rt") as f:
        for r in map(json.loads, f):
            d = r["data"]
            if re.search(r"\bbidco\b", d.get("name") or "", re.I) and not d.get("ceased_on"):
                o = owner(d)
                records.append({"company": r["company_number"], "bidco": o["name"], "number": o["number"], "from": o["from"]})
    stopped = False
    try:
        for r in records:
            if not r["number"]:
                r["number"] = by_name(r["bidco"], key)
                r["matched_by_name"] = bool(r["number"])
        level = {r["number"] for r in records} - {""}
        for _ in range(MAX_LEVELS):
            todo = sorted(level - set(seen))
            with ThreadPoolExecutor(4) as pool:
                jobs = [(n, pool.submit(look_up, n, key)) for n in todo]
            for n, j in jobs:
                try:
                    seen[n] = j.result()
                except Budget:
                    stopped = True
            if stopped:
                break
            level = {o["number"] for n in level for o in seen[n]["owners"] if o.get("number")} - {""}
            if not level:
                break
    except Budget:
        stopped = True
    cache_file.write_text(json.dumps(seen, indent=1))

    def climb(num, path):
        c = seen.get(num)
        if not c or num in path or len(path) >= MAX_LEVELS:
            return []
        return [{**o, "level": len(path) + 1, "above": climb(o["number"], path + [num]) if o.get("number") else []}
                for o in c["owners"]]
    for r in records:
        r["owners"] = climb(r["number"], [])
    (out / "chains.json").write_text(json.dumps(records, indent=1))
    with open(out / "bidco_chains.jsonl", "w") as f:
        for num in dict.fromkeys(r["number"] or r["bidco"] for r in records):
            same = [r for r in records if (r["number"] or r["bidco"]) == num]
            f.write(json.dumps(flat(same, seen), ensure_ascii=False) + "\n")
    print(f"{api.calls} requests; {len(records)} records; {len(seen)} companies looked up;",
          "STOPPED at the request limit, rerun in 5 minutes" if stopped else "complete")


def links(folder):
    """{owner's number: [(company it controls, since)]} and {number: name}, from a filtered register."""
    parts = sorted(Path(folder).glob("part*.jsonl.gz")) or sys.exit("No register found there.")
    down, names = {}, {}
    for part in parts:
        with gzip.open(part, "rt") as f:
            for r in map(json.loads, f):
                d = r["data"]
                num = number((d.get("identification") or {}).get("registration_number"))
                if num and not d.get("ceased_on"):
                    down.setdefault(num, []).append((r["company_number"], d.get("notified_on") or ""))
                    names.setdefault(num, (d.get("name") or "").strip())
    return down, names


def below(top, down):
    """Everything under a company, nearest first: (level, company, since). Each company once, even if ownership is circular."""
    seen, rows = {top}, []

    def walk(num, level):
        for company, since in sorted(down.get(num, []), key=lambda x: (x[1], x[0])):
            if company not in seen:
                seen.add(company)
                rows.append((level, company, since))
                walk(company, level + 1)
    walk(top, 1)
    return rows


def show_below(folder, tops):
    down, names = links(folder)
    for top in map(number, tops):
        rows = below(top, down)
        print(f"{top}  {names.get(top, '(owns nothing in this register)')}: {len(rows)} companies below")
        for level, company, since in rows:
            print("   " * level + f"└─ {company}  {names.get(company, '')}  since {since}")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "up":
        up(*sys.argv[2:])
    elif len(sys.argv) >= 4 and sys.argv[1] == "down":
        show_below(sys.argv[2], sys.argv[3:])
    else:
        sys.exit(__doc__)
