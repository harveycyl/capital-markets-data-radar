#!/usr/bin/env python3
"""Download the free Companies House bulk files and keep only what is needed. Standard library only.

    python3 ch/register.py owners <output_folder>                   # who controls UK companies: corporate owners only
    python3 ch/register.py tech <register_folder> <output_folder>   # live technology companies with a corporate owner
    python3 ch/register.py companies <register_folder> <output_folder>   # the same for every industry

Keep the output folders git-ignored. Both files come in zip parts; each original is deleted as soon as it is filtered.
`owners`  about 33 parts -> <output_folder>/<date>/partNN.jsonl.gz. Records of individual people are not kept.
          Finished parts are skipped on a rerun.
`tech`    about 7 parts -> <output_folder>/tech_companies_<date>.jsonl.gz (or all_companies_<date>.jsonl.gz): number, name, industry codes, incorporation
          date and accounts type. The ownership register has no industry codes; this list does.
"""
import collections
import csv
import gzip
import io
import json
import re
import sys
import tempfile
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SITE = "https://download.companieshouse.gov.uk/"
KEEP = ("corporate-entity", "legal-person")
# software publishing, computer consultancy and other IT services, data processing, hosting and web portals
TECH = re.compile(r"^(5821|5829|620|631)\d*")
PARALLEL = 3


def fetch(name, dest):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(SITE + name, timeout=60) as r, open(dest, "wb") as f:
                size = int(r.headers.get("Content-Length") or 0)
                while True:
                    block = r.read(1 << 20)
                    if not block:
                        break
                    f.write(block)
            if size and Path(dest).stat().st_size != size:
                raise OSError("incomplete download")
            return
        except OSError:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def owners_part(name, out):
    kinds, kept = collections.Counter(), 0
    part = out.with_suffix(".partial")
    with tempfile.TemporaryDirectory() as tmp:          # the original is removed when this block ends
        z = Path(tmp) / name
        fetch(name, z)
        with zipfile.ZipFile(z) as zf, gzip.open(part, "wb") as g:
            for member in zf.namelist():
                with zf.open(member) as f:              # reading to the end also checks the zip's checksum
                    for line in f:
                        kind = (json.loads(line).get("data") or {}).get("kind", "?")
                        kinds[kind] += 1
                        if kind.startswith(KEEP):
                            g.write(line if line.endswith(b"\n") else line + b"\n")
                            kept += 1
    part.rename(out)
    return {"part": out.name, "records": sum(kinds.values()), "kept": kept, "bytes": out.stat().st_size, "kinds": kinds}


def owners(folder):
    page = urllib.request.urlopen(SITE + "en_pscdata.html", timeout=30).read().decode()
    names = sorted(set(re.findall(r'href="(psc-snapshot-(\d{4}-\d\d-\d\d)_(\d+)of(\d+)\.zip)"', page)), key=lambda m: int(m[2]))
    if not names or len(names) != int(names[0][3]) or len({m[1] for m in names}) != 1:
        sys.exit("The download page doesn't list one complete snapshot; try again later.")
    out = Path(folder) / names[0][1]
    out.mkdir(parents=True, exist_ok=True)
    todo = [(m[0], out / f"part{int(m[2]):02d}.jsonl.gz") for m in names]
    todo = [t for t in todo if not t[1].exists()]
    print(f"snapshot {names[0][1]}: {len(names)} parts, {len(todo)} to do", flush=True)
    with ThreadPoolExecutor(PARALLEL) as pool, open(out / "log.jsonl", "a") as log:
        for r in pool.map(lambda t: owners_part(*t), todo):
            log.write(json.dumps(r) + "\n"); log.flush()
            print(f"{r['part']}: {r['records']:,} records, kept {r['kept']:,}, {r['bytes'] / 1e6:.1f} MB", flush=True)
    print("done", flush=True)


def controlled(part):
    with gzip.open(part, "rt") as f:
        return {r["company_number"] for r in map(json.loads, f) if not r["data"].get("ceased_on")}


def tech_part(name, wanted, every=False):
    seen, kept = 0, []
    with tempfile.TemporaryDirectory() as tmp:
        z = Path(tmp) / name
        fetch(name, z)
        with zipfile.ZipFile(z) as zf:
            for member in zf.namelist():
                with zf.open(member) as f:
                    rows = csv.DictReader(io.TextIOWrapper(f, "utf-8", errors="replace"), skipinitialspace=True)
                    rows.fieldnames = [h.strip() for h in rows.fieldnames]
                    for r in rows:
                        seen += 1
                        if r["CompanyNumber"] not in wanted or not r["CompanyStatus"].startswith("Active"):
                            continue
                        sic = [r[f"SICCode.SicText_{i}"] for i in range(1, 5) if r[f"SICCode.SicText_{i}"]]
                        if every or any(TECH.match(s) for s in sic):
                            kept.append({"number": r["CompanyNumber"], "name": r["CompanyName"], "sic": sic,
                                         "incorporated": r["IncorporationDate"], "accounts": r["Accounts.AccountCategory"]})
    print(f"{name}: {seen:,} companies, kept {len(kept):,}", flush=True)
    return seen, kept


def tech(register, folder, every=False):
    page = urllib.request.urlopen(SITE + "en_output.html", timeout=30).read().decode()
    names = sorted(set(re.findall(r"(BasicCompanyData-(\d{4}-\d\d-\d\d)-part(\d+)_(\d+)\.zip)", page)), key=lambda m: int(m[2]))
    if not names or len(names) != int(names[0][3]) or len({m[1] for m in names}) != 1:
        sys.exit("The download page doesn't list one complete company list; try again later.")
    parts = sorted(Path(register).glob("part*.jsonl.gz")) or sys.exit("No ownership snapshot found there.")
    with ThreadPoolExecutor(PARALLEL) as pool:
        wanted = set().union(*pool.map(controlled, parts))
        print(f"companies with a corporate owner: {len(wanted):,}", flush=True)
        done = list(pool.map(lambda m: tech_part(m[0], wanted, every), names))
    out = Path(folder) / f"{'all' if every else 'tech'}_companies_{names[0][1]}.jsonl.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt") as g:
        for _, kept in done:
            g.writelines(json.dumps(k) + "\n" for k in kept)
    print(f"{out.name}: {sum(s for s, _ in done):,} companies read, {sum(len(k) for _, k in done):,} kept, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "owners":
        owners(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] in ("tech", "companies"):
        tech(*sys.argv[2:], every=sys.argv[1] == "companies")
    else:
        sys.exit(__doc__)
