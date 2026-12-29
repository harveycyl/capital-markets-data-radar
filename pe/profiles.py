#!/usr/bin/env python3
"""The PE profile database: firms, the entities they own through, what they own and what they bought. Standard library only.

    python3 pe/profiles.py build <register_folder> <all_companies.jsonl.gz>   # from ch/register.py; about a minute, plus a live check
    python3 pe/profiles.py add "Firm name" ["name pattern"]                   # then build again
    python3 pe/profiles.py show "Firm name"
    python3 pe/pages.py                                                       # one page per firm and an index; build does this too
    python3 pe/profiles.py export <folder>                                    # one JSON-lines file per table, for the notebooks
    python3 pe/profiles.py names                                              # rewrite the list used by tools/check_names.py

Reads pe/private/inputs/: firms.csv (firms I know), funds.csv (fund sizes and what each firm says it invests in, with sources), vehicles.csv (entities that don't carry the firm's name),
portfolio/<firm>.csv (the company list on a firm's website: company, formerly), announced.csv (deals I read about),
company_names.csv (number, name, created: closed companies the register file no longer names) and exclusions.txt (never report these).
Everything it writes stays in pe/private/, which Git ignores.

Build makes a new file and swaps it in, so a failed run leaves the old database as it was. Kept from the old one:
the day each firm and deal was first seen, my decisions on firms, and my notes on what I did.
"""
import csv
import datetime as dt
import gzip
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "ch"))
import api  # noqa: E402
import deals as D  # noqa: E402
import sectors  # noqa: E402
from api import number as clean_number  # noqa: E402
from match_ads import core  # noqa: E402

BACKUPS = 8
TECH = re.compile(r"^(5821|5829|620|631)")
NO_SECTOR = {"64209", "64203", "70100", "82990", "74990", "96090", "99999"}     # holding companies and "other": they say nothing
FUND = ("model", "fund", "size", "gbp_m", "closed", "source", "size_note", "invests_in", "says", "data_people")     # from funds.csv
SCHEMA = """
create table firms (name text primary key, status text, watch text, found_by text, first_seen text, evidence text, website text,
    note text, investments int, bought_12m int, last_deal text, model text, fund text, size text, gbp_m int, closed text, source text,
    size_note text, invests_in text, says text, data_people text);
create table vehicles (firm text, number text, name text, link text, evidence text);
create table holdings (firm text, investment int, number text, name text, since text, created text, tech int, link text, sector text, field text);
create table owners (firm text, number text, owner_number text, owner text, since text, ended text);
create table deals (firm text, kind text, date text, number text, company text, also text, buyer_number text, buyer text,
    buyer_created text, sellers text, gave_up_control text, tech int, first_seen text, primary key (firm, number, date));
create table signals (firm text, kind text, date text, number text, company text, what text, link text);
create table actions (date text, firm text, company text, what text);
create table portfolio (firm text, company text, formerly text);
create table runs (built text, register text, since text, firms int, deals int);
"""


class Paths:
    def __init__(self, private):
        self.private = Path(private)
        self.inputs = self.private / "inputs"
        self.db = self.private / "data" / "pe.db"
        self.ads = self.private / "data" / "data_ads.jsonl"
        self.employers = self.private / "data" / "employers.jsonl"
        self.rules = self.private / "rules" / "fund_rules.json"
        self.names = self.private / "names.txt"


# ---------- reading ----------

def rows_of(path):
    if not path.is_file():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f)) if path.suffix == ".csv" else [json.loads(line) for line in f]


def lines_of(path):
    return [x for x in (line.split("#")[0].strip() for line in path.read_text().splitlines()) if x] if path.is_file() else []


def read_part(path):
    out = []
    with gzip.open(path, "rt") as f:
        for r in map(json.loads, f):
            d = r["data"]
            i = d.get("identification") or {}
            out.append((r["company_number"], " ".join((d.get("name") or "").split()), clean_number(i.get("registration_number")),
                        d.get("notified_on") or "", d.get("ceased_on") or "", i.get("legal_form") or ""))
    return out


def read_register(folder, companies_file):
    """(Register, {(owner name, owner number): legal form})"""
    parts = sorted(Path(folder).glob("part*.jsonl.gz")) or sys.exit("No register found there.")
    with ProcessPoolExecutor(4) as pool:
        raw = [r for part in pool.map(read_part, parts) for r in part]
    companies, sectors = {}, {}
    with gzip.open(companies_file, "rt") as f:
        for r in map(json.loads, f):
            created = "-".join(reversed(r["incorporated"].split("/"))) if r["incorporated"] else ""
            companies[r["number"]] = (r["name"], created, [s.split(" ")[0] for s in r["sic"]])
            sectors.update(s.split(" - ", 1) for s in r["sic"] if " - " in s)
    register = D.Register([D.Record(*r[:5]) for r in raw], companies)
    register.sectors = sectors
    return register, {(r[1], r[2]): r[5] for r in raw}


# ---------- working out ----------

def profile(register, pattern, extra, since, excluded):
    """Everything about one firm: its entities, what it holds, and its deals."""
    own, direct = D.vehicles(register, pattern, extra)
    return (own, *holdings_and_deals(register, own, direct, pattern, since, excluded))


def holdings_and_deals(register, own, direct, pattern, since, excluded):
    first = D.came_in(register, direct)
    held, found = [], []
    for n, group in enumerate(sorted(D.groups(register, own, direct, pattern), key=min), 1):
        group = {c for c in group if c not in excluded}
        held += [(n, c, first.get(c, "")) for c in sorted(group)]
        found += D.deals(register, group, first, since)
    return held, found


def who_left(owners, date):
    """Who gave up control of a company around a date, from its live register entry. No one is named."""
    if owners is None:
        return "not checked"
    near = [o for o in owners if o.get("ceased_on") and abs(D.days(o["ceased_on"], date) or 0) <= 40]
    if any("individual" in o.get("kind", "") for o in near):
        return "people"
    return "a company" if near else "nobody then"


def check_live(found, already):
    """{(company, date): who left} for purchases. A real purchase normally shows someone giving up control at the time."""
    result = {k: v for k, v in already.items() if v in ("people", "a company")}
    todo = sorted({(d["company"], d["date"]) for d in found if not d["kind"].startswith("set up")} - set(result))
    if not todo:
        return result
    key = api.load_key()

    def one(number):
        try:
            return number, (api.get(f"/company/{number}/persons-with-significant-control?items_per_page=100", key) or {}).get("items", [])
        except api.Budget:
            return number, None
    with ThreadPoolExecutor(6) as pool:
        live = dict(pool.map(one, sorted({c for c, _ in todo})))
    result.update({(c, date): who_left(live[c], date) for c, date in todo})
    missed = sum(v == "not checked" for v in result.values())
    if missed:
        print(f"{missed} purchases not checked: the request limit was reached. Build again in 5 minutes.")
    return result


def unknown_firms(register, forms, rules, known):
    """{firm: its records as an owner} for owners that look like a fund and match no firm I know."""
    word, form, legal, cut = (re.compile(rules[k], re.I) for k in ("fund_word", "fund_form", "legal_form", "same_firm"))
    brand_of, firms = {}, defaultdict(list)
    for r in register.records:
        key = (r.owner, r.number)
        if key not in brand_of:
            brand_of[key] = ""
            if word.search(r.owner) and (form.search(r.owner) or legal.search(forms.get(key, ""))) and not any(k.search(r.owner) for k in known):
                plain = re.sub(r"^the ", "", r.owner.lower().replace("’", "'"))
                brand_of[key] = cut.sub("", plain, count=1).strip(" (,.-&")
        if len(brand_of[key]) > 2:
            firms[brand_of[key]].append(r)
    return firms


def candidates(register, forms, rules, known, since, excluded):
    """Unknown fund-like owners that bought at least one company through a shell since the date."""
    out = []
    for brand, direct in unknown_firms(register, forms, rules, known).items():
        if not any((r.ended or "9999") >= since for r in direct):
            continue
        pattern = "^(the )?" + re.escape(brand).replace("'", ".") + r"\b"
        own = D.trusted(register, {r.number: r.owner for r in direct if r.number}, re.compile(pattern, re.I))
        held, found = holdings_and_deals(register, own, direct, pattern, since, excluded)
        if any(d["buyer"] and D.SHELL.search(register.name(d["buyer"])) for d in found):
            out.append((brand.title(), own, held, found))
    return out


def portfolios(paths):
    """{firm: the companies on its website}"""
    return {f.stem: [r for r in rows_of(f) if r["company"]] for f in sorted((paths.inputs / "portfolio").glob("*.csv"))}


def portfolio_names(rows):
    """Every name, old and new: 'Acme and Bolt' in formerly is two names."""
    return [n.strip() for r in rows for n in [r["company"], *re.split(r", | and ", r.get("formerly") or "")] if n.strip()]


def by_portfolio(register, names):
    """Companies whose name matches one on a firm's website. A name match alone can be the wrong company."""
    want = {core(n) for n in names if len(core(n)) > 4}
    return [n for n, (name, _, _) in register.companies.items() if core(name) in want]


# ---------- writing ----------

def kept(db):
    """What a rebuild must not lose."""
    old = {"firms": {}, "deals": {}, "checked": {}, "actions": []}
    if db.is_file():
        con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)      # immutable: no lock files on a network share
        old["firms"] = {r[0]: r[1:] for r in con.execute("select name, status, watch, first_seen from firms")}
        old["deals"] = {r[:3]: r[3] for r in con.execute("select firm, number, date, first_seen from deals")}
        old["checked"] = {r[:2]: r[2] for r in con.execute("select number, date, gave_up_control from deals")}
        old["actions"] = con.execute("select * from actions").fetchall()
        con.close()
    return old


def swap_in(new, db, today):
    db.parent.mkdir(parents=True, exist_ok=True)
    if db.is_file():
        folder = db.parent / "backups"
        folder.mkdir(exist_ok=True)
        shutil.copyfile(db, folder / f"pe-{today}.db")
        for old in sorted(folder.glob("pe-*.db"))[:-BACKUPS]:
            old.unlink()
    beside = db.with_suffix(".new")
    shutil.copyfile(new, beside)
    if beside.stat().st_size != Path(new).stat().st_size:
        sys.exit("The copy is incomplete; the old database is unchanged.")
    os.replace(beside, db)


def build(folder, companies_file, paths, today=None, check=check_live):
    today = today or dt.date.today().isoformat()
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    firms = rows_of(paths.inputs / "firms.csv") or sys.exit("No firms in inputs/firms.csv.")
    rules = json.loads(paths.rules.read_text())
    extra = defaultdict(list)
    for v in rows_of(paths.inputs / "vehicles.csv"):
        extra[v["firm"]].append(v)
    funds = {r["firm"]: r for r in rows_of(paths.inputs / "funds.csv")}
    unknown = set(funds) - {f["name"] for f in firms}
    if unknown:
        sys.exit(f"In funds.csv but not in firms.csv: {', '.join(sorted(unknown))}")
    skip = [x.lower() for x in lines_of(paths.inputs / "exclusions.txt")]
    if not skip:
        print("Note: inputs/exclusions.txt is missing or empty, so nothing is left out.")
    register, forms = read_register(folder, companies_file)
    excluded = {n for n in register.up if n.lower() in skip or any(s in register.name(n).lower() for s in skip if not s.isdigit())} if skip else set()
    for r in rows_of(paths.inputs / "company_names.csv"):
        register.companies.setdefault(r["number"], (r["name"], r["created"], []))
    old = kept(paths.db)

    done = []                                               # (firm row, own, held, deals)
    for f in firms:
        own, held, found = profile(register, f["pattern"], [v["number"] for v in extra[f["name"]]], since, excluded)
        done.append((f, own, held, found))
    known = [re.compile(f["pattern"], re.I) for f in firms]
    listed = {f["name"].lower() for f in firms}
    for name, own, held, found in candidates(register, forms, rules, known, since, excluded):
        if name.lower() not in listed:
            status, watch, _ = old["firms"].get(name, ("candidate", "no", ""))
            done.append(({"name": name, "status": status, "watch": watch, "found_by": "Bidco search", "evidence": "fund-like owner of a buying company",
                          "website": "", "note": ""}, own, held, found))

    left = check([d for *_, found in done for d in found], old["checked"])
    tech = lambda n: int(any(TECH.match(s) for s in register.companies.get(n, ("", "", []))[2]))  # noqa: E731
    sector = lambda n: next((register.sectors.get(s, "") for s in register.companies.get(n, ("", "", []))[2] if s not in NO_SECTOR), "")  # noqa: E731
    field = lambda n: sectors.field(register.companies.get(n, ("", "", []))[2])  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        new = Path(tmp) / "pe.db"
        con = sqlite3.connect(new)
        con.executescript(SCHEMA)
        total = 0
        for f, own, held, found in done:
            name = f["name"]
            inferred = {v["number"]: v for v in extra[name]}
            first = old["firms"].get(name, ("", "", today))[2] or today
            bought = [d for d in found if not d["kind"].startswith("set up")]
            fund = funds.get(name, {})
            con.execute(f"insert into firms values ({','.join('?' * (11 + len(FUND)))})", (name, f["status"], f["watch"], f["found_by"], first, f["evidence"], f["website"],
                        f["note"], len({h[0] for h in held}), len(bought), max((d["date"] for d in bought), default=""),
                        *(int(fund["gbp_m"]) if k == "gbp_m" and fund.get(k) else None if k == "gbp_m" else fund.get(k, "") for k in FUND)))
            con.executemany("insert into vehicles values (?,?,?,?,?)", [(name, n, own[n], inferred[n]["link"] if n in inferred else "name matches",
                            inferred[n]["evidence"] if n in inferred else "") for n in sorted(own)])
            con.executemany("insert into holdings values (?,?,?,?,?,?,?,?,?,?)", [(name, g, n, register.name(n), s, register.created(n), tech(n), "register", sector(n), field(n)) for g, n, s in held])
            con.executemany("insert into owners values (?,?,?,?,?,?)", [(name, n, r.number, r.owner, r.since, r.ended) for _, n, _ in held for r in register.up[n]])
            for d in found:
                con.execute("insert or ignore into deals values (?,?,?,?,?,?,?,?,?,?,?,?,?)", (name, d["kind"], d["date"], d["company"], register.name(d["company"]),
                            "; ".join(register.name(c) for c in d["also"]), d["buyer"], register.name(d["buyer"]), register.created(d["buyer"]), "; ".join(s for s in d["sellers"] if not any(x in s.lower() for x in skip)),
                            left.get((d["company"], d["date"]), ""),
                            max(map(tech, [d["company"], *d["also"]])), old["deals"].get((name, d["company"], d["date"]), today)))
            total += len(found)
        for firm, rows in portfolios(paths).items():
            con.executemany("insert into portfolio values (?,?,?)", [(firm, r["company"], r["formerly"]) for r in rows])
            names = portfolio_names(rows)
            con.executemany("insert into holdings values (?,?,?,?,?,?,?,?,?,?)", [(firm, 0, n, register.name(n), "", register.created(n), tech(n), "same name as on its website, unchecked", sector(n), field(n))
                            for n in by_portfolio(register, names) if n not in excluded])
        add_signals(con, paths, firms)
        con.executemany("insert into actions values (?,?,?,?)", old["actions"])
        con.execute("insert into runs values (?,?,?,?,?)", (today, Path(folder).name, since, len(done), total))
        con.commit()
        con.close()
        swap_in(new, paths.db, today)
    print(f"{len(firms)} known firms, {len(done) - len(firms)} candidates, {total} deals since {since}")
    write_names(paths)


def add_signals(con, paths, firms):
    """Data and AI job ads by a held company or by a firm itself, and announced deals that aren't on the register yet."""
    held = defaultdict(set)
    for firm, number, company in con.execute("select firm, number, name from holdings where link = 'register'"):
        held[number].add((firm, company))
    matched = defaultdict(set)
    for e in rows_of(paths.employers):
        matched[e["employer"]].add(e["number"])
    rows = set()
    for ad in rows_of(paths.ads):
        date = "-".join(reversed((ad.get("posted") or "").split("/")))
        for number in matched.get(ad["employer"], ()):
            rows |= {(firm, "company hires data people", date, number, company, ad["title"], ad["url"]) for firm, company in held.get(number, ())}
        rows |= {(f["name"], "firm hires data people", date, "", "", ad["title"], ad["url"]) for f in firms if re.search(f["pattern"], ad["employer"], re.I)}
    rows |= {(a["firm"], "announced deal", a["date"], "", a["company"], a["what"], a["link"]) for a in rows_of(paths.inputs / "announced.csv")}
    con.executemany("insert into signals values (?,?,?,?,?,?,?)", sorted(rows))


def write_names(paths):
    """Every real name and company number this project knows, for tools/check_names.py. Kept on this computer so commits work when the NAS is off."""
    con = sqlite3.connect(f"file:{paths.db}?mode=ro&immutable=1", uri=True)
    names = {r[0] for q in ("select name from firms", "select name from vehicles", "select name from holdings", "select company from deals",
                            "select buyer from deals", "select number from vehicles where length(number) = 8 and number > '00001000'",
                            "select number from holdings") for r in con.execute(q)}
    con.close()
    names |= {r["employer"] for r in rows_of(paths.ads)}
    names |= {n for rows in portfolios(paths).values() for n in portfolio_names(rows)}
    names |= {x for x in lines_of(paths.inputs / "exclusions.txt")}
    names = sorted({" ".join(n.replace("#", " ").split()) for n in names if n} - {""})
    paths.names.write_text(f"# Written by pe/profiles.py on {dt.date.today()}. Don't edit: add names to inputs/known_names.txt.\n" + "\n".join(names) + "\n")
    print(f"{len(names)} names written for the name check")


# ---------- the other commands ----------

def add(paths, name, pattern=""):
    file = paths.inputs / "firms.csv"
    rows = rows_of(file)
    if any(r["name"].lower() == name.lower() for r in rows):
        sys.exit(f"{name} is already on the list.")
    pattern = pattern or "^" + re.escape(name.lower()) + r"\b"
    re.compile(pattern)
    with open(file, "a", newline="") as f:
        csv.writer(f).writerow([name, "candidate", "yes", "added by me", pattern, "", "", ""])
    print(f"Added {name} (pattern {pattern}). Build again to fill in its profile.")


def show(paths, name):
    con = sqlite3.connect(f"file:{paths.db}?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    f = con.execute("select * from firms where lower(name) = lower(?)", (name,)).fetchone() or sys.exit(f"{name} isn't in the database.")
    print("\n".join(f"{k:12} {f[k]}" for k in f.keys() if f[k] not in ("", None)))
    for d in con.execute("select * from deals where firm = ? order by date desc", (f["name"],)):
        print(f"{d['date']}  {d['kind']:26} {d['company']}" + (f"  < {d['buyer']}" if d["buyer"] else "") + f"  [gave up control: {d['gave_up_control']}]")
    for s in con.execute("select * from signals where firm = ? order by date desc", (f["name"],)):
        print(f"{s['date']}  {s['kind']}: {s['what']} {s['company']} {s['link']}")
    con.close()


def export(paths, folder):
    Path(folder).mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{paths.db}?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    for table in ("firms", "vehicles", "holdings", "owners", "deals", "signals", "portfolio", "runs"):
        rows = [dict(r) for r in con.execute(f"select * from {table}")]
        (Path(folder) / f"{table}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        print(f"{table}: {len(rows)}")
    con.close()


def main(args, paths=None):
    paths = paths or Paths(HERE / "private")
    command, rest = (args[0], args[1:]) if args else ("", [])
    if command == "build" and len(rest) == 2:
        build(*rest, paths)
        import pages
        pages.write(paths.db, paths.private / "profiles", paths.private / "rules" / "wording.json", paths.inputs / "structure", paths.inputs / "purchases")
    elif command == "add" and len(rest) in (1, 2):
        add(paths, *rest)
    elif command == "show" and len(rest) == 1:
        show(paths, *rest)
    elif command == "export" and len(rest) == 1:
        export(paths, *rest)
    elif command == "names" and not rest:
        write_names(paths)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
