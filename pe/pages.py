#!/usr/bin/env python3
"""One short page per firm, and lists that sort the firms by fund size, then by what they invest in. Standard library only.

    python3 pe/pages.py      # reads pe/private/data/pe.db, writes pe/private/profiles/

The facts are rewritten each time. Everything from "## My notes" to the end of a page is mine and is never changed.
One page per firm in funds/. Three lists in doc/: firms-by-size.md (the firms), companies.md (who they own) and to-review.md (names I haven't decided on).

Up to LARGE, both the firm and its companies are listed. Above that, only its companies and joint ventures are. A firm without a published fund size is looked at now and then.
Points only order the lists; each one is shown with its reason.
"""
import csv
import datetime as dt
import json
import re
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sectors  # noqa: E402
from deals import SHELL, SHELL_AGE, ESTABLISHED, days  # noqa: E402

NOTES = "## My notes"
REGISTER_START = "2016-06-30"     # the register opened in April 2016, so dates up to here are often just the first filing
MOST = 15               # earlier purchases shown on a page
RECENT = 183            # days a new investment counts as fresh
DATA_JOB = re.compile(r"\b(data|analytics?|ai|ml|bi|machine learning|reporting|insights?)\b", re.I)
LARGE = 5000            # £m
BANDS = [("Large", LARGE, "over £5bn"), ("Upper mid", 1500, "£1.5bn to £5bn"), ("Mid", 500, "£500m to £1.5bn"), ("Lower mid", 150, "£150m to £500m"), ("Small", 0, "under £150m")]
NO_SIZE = "Revisit now and then"
ENOUGH = 3              # purchases in 12 months: fewer suggests little data work, so the name isn't worth a review
LABELS = {"Active in data": "has its own data or AI people, or a company with a data job ad, and is buying",
          "Busy buying": "a new investment or an announced deal in the past 6 months, or 3 or more backed-up purchases in 12",
          "May buy soon": "a new shell with nothing bought yet",
          "Quiet": "none of these in the register",
          "Companies only": "so large that its companies and joint ventures say more than the firm does"}
NOT_A_PARTNER = re.compile(r"\b(gp|general partner|trustees?|nominees?|carry|kroll|management compan(y|ies))\b", re.I)
SMALL = {"Of", "And", "The", "In", "For", "To"}
PLUMBING = re.compile(r"\b(noteco|partnerco|equityco|debtco|nominees?|trustees?|trust corporation|gp|funds?|project|hamsard|footco|central services|secretar\w+)\b", re.I)
REGISTER = "https://find-and-update.company-information.service.gov.uk/company/"


def nice(name):
    """'OAK BIDCO LIMITED' -> 'Oak Bidco'"""
    name = re.sub(r"\s+(limited|ltd|llp|plc)\.?$", "", name.strip(), flags=re.I)
    if not name.isupper():
        return name
    def initials(w):
        w = re.sub(r"\W", "", w)
        return len(w) < 3 and w != "CO" or len(w) == 3 and not re.search("[AEIOU]", w) or bool(re.search(r"\d", w))
    words = [w if initials(w) and w.title() not in SMALL else re.sub(r"[A-Z]+('[A-Z]+)?", lambda m: m[0].capitalize(), w)
             for w in name.split()]
    return " ".join(w.lower() if i and w.title() in SMALL else w for i, w in enumerate(words))


def day(iso):
    return f"{int(iso[8:])} {dt.date.fromisoformat(iso):%b %Y}" if iso else "unknown"


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def table(head, rows):
    clean = [[str(c).replace("|", "/") for c in r] for r in rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in [head, ["---"] * len(head), *clean])


class Group:
    """Companies one firm holds together."""

    def __init__(self, firm, rows, owners, deals, signals, today):
        self.firm, self.rows, self.today = firm, {r["number"]: r for r in rows}, today
        self.owners = {n: owners.get(n, []) for n in self.rows}
        self.deals = sorted((d for d in deals if d["number"] in self.rows), key=lambda d: d["date"], reverse=True)
        self.bought = [d for d in self.deals if not d["kind"].startswith("set up")]
        self.waiting = [d for d in self.deals if d["kind"].startswith("set up")]
        self.jobs = [s for s in signals if s["number"] in self.rows]
        self.main = self.business()
        self.name = nice(self.main["name"]) or self.main["number"]
        sectors = [r["sector"] for r in rows if r["sector"]]
        self.sector = self.main["sector"] or (statistics.mode(sorted(sectors)) if sectors else "not stated")
        self.reasons = self.why()
        self.points = sum(p for p, _ in self.reasons)

    def shell(self, n):
        return bool(SHELL.search(self.rows[n]["name"]))

    def parents(self, n):
        return [o["owner_number"] for o in self.owners[n] if not o["ended"] and o["owner_number"] in self.rows]

    def business(self):
        """The company the group is about: the first real business to join, best if a shell bought it."""
        new = {d["number"] for d in self.bought if d["kind"] == "new investment"}

        def rank(r):
            n = r["number"]
            return (n not in new, self.shell(n), not r["name"], bool(PLUMBING.search(r["name"])), r["since"] or "9999", not any(self.shell(p) for p in self.parents(n)), r["created"] or "9999", n)
        return min(self.rows.values(), key=rank)

    def why(self):
        out = []
        jobs = {s["what"] for s in self.jobs if DATA_JOB.search(s["what"])}
        if jobs:
            out.append((3, "advertised: " + ", ".join(sorted(jobs))))
        solid = [d for d in self.bought if d["gave_up_control"] in ("people", "a company")]
        added = [d for d in solid if d["kind"] == "add-on"]
        if added:
            out.append((min(len(added), 3), f"bought {plural(len(added), 'company', 'companies')} in 12 months"))
        new = [d for d in solid if d["kind"] == "new investment"]
        if new:
            out.append((2 if days(new[0]["date"], self.today) <= RECENT else 1, f"new investment {day(new[0]['date'])}"))
        return out

    def tree(self):
        """The way down to the business and whatever joined in the past 12 months. Shells in a row share one line."""
        keep = {self.main["number"]} | {d["number"] for d in self.deals}
        up, todo = set(), list(keep)
        while todo:
            n = todo.pop()
            if n not in up:
                up.add(n)
                todo += self.parents(n)
        under = defaultdict(list)
        for n in up:
            for p in self.parents(n)[:1]:
                under[p].append(n)
        tops = sorted(n for n in up if not self.parents(n))
        lines, done = [], set()
        note = {d["number"]: f"{'add-on' if d['kind'] == 'add-on' else 'bought'} {day(d['date'])}" for d in self.bought}

        def together(a, b):
            gap = days(self.rows[a]["created"], self.rows[b]["created"])
            return self.shell(b) and b not in note and gap is not None and abs(gap) <= 60

        def when(n):
            made, since, above = self.rows[n]["created"], self.rows[n]["since"], self.parents(n)
            if self.shell(n):
                return f"created {day(made)}"
            if since <= REGISTER_START:
                return "held since 2016 or before"
            took_over = (not above or any(self.shell(p) for p in above)) and (days(made, since) or 0) >= ESTABLISHED
            return f"{'bought' if took_over else 'joined'} {day(since)}"

        def draw(n, lead, last):
            if n in done:
                return
            chain = [n]
            while self.shell(chain[-1]) and len(under[chain[-1]]) == 1 and together(chain[-1], under[chain[-1]][0]):
                chain.append(under[chain[-1]][0])
            done.update(chain)
            text = note.get(n) or when(n)
            lines.append(lead + ("└─ " if last else "├─ ") + " → ".join(nice(self.rows[c]["name"]) or c for c in chain) + "   " + text)
            below = sorted(under[chain[-1]], key=lambda c: (self.rows[c]["since"], c))
            for c in below:
                draw(c, lead + ("   " if last else "│  "), c == below[-1])
        for n in tops:
            draw(n, "", n == tops[-1])
        hidden = len(self.rows) - len(done)
        return lines + ([f"   and {plural(hidden, 'more company', 'more companies')} in this group"] if hidden else [])


def habits(groups, own):
    """How a firm sets up its purchases, from every group it holds."""
    gaps, steps, swapped, with_shell, layers = [], defaultdict(int), 0, 0, 0
    for g in groups:
        shells = [n for n in g.rows if g.shell(n)]
        buys = [(r["since"], p) for n, r in g.rows.items() if not g.shell(n) and (days(r["created"], r["since"]) or 0) >= ESTABLISHED
                for p in g.parents(n) if g.shell(p) and 0 <= (days(g.rows[p]["created"], r["since"]) if g.rows[p]["created"] else -1) < SHELL_AGE]
        if not buys:
            continue
        since, buyer = min(buys)
        with_shell += 1
        gaps.append(days(g.rows[buyer]["created"], since))
        near = [n for n in shells if abs(days(g.rows[n]["created"], g.rows[buyer]["created"]) or 0) <= 60 and g.rows[n]["created"]]
        layers += len(near)
        for word in ("Topco", "Holdco", "Midco", "Bidco", "Finco", "Newco"):
            steps[word] += any(word.lower() in g.rows[n]["name"].lower() for n in near)
        ends = {o["ended"] for n in near for o in g.owners[n] if o["ended"] and o["owner_number"] in own}
        starts = {o["since"] for n in near for o in g.owners[n] if not o["ended"] and o["owner_number"] in own}
        swapped += bool(ends & starts)
    if not gaps:
        return ["Not enough purchases through a new shell to see a pattern."]
    usual = [w for w in ("Topco", "Holdco", "Midco", "Newco", "Finco", "Bidco") if steps[w] * 2 >= with_shell]
    out = [f"Usual shells: {' → '.join(usual) or 'no fixed names'} (seen in {plural(with_shell, 'purchase')})"]
    out.append(f"The buying shell is created {round(statistics.median(gaps))} days before the purchase"
               + (f" (middle value; from {min(gaps)} to {max(gaps)})" if len(gaps) > 1 else " (one case)"))
    if swapped:
        out.append(f"One of the firm's own entities holds the shells first, then another takes over on the same day ({swapped} of {with_shell})")
    return out


def earlier(groups, since):
    """Purchases before the 12-month window, newest first: [(date, group, company number, buyer)]. An older company that came straight under the firm or one of its shells."""
    out = []
    for g in groups:
        for n, r in g.rows.items():
            above = g.parents(n)
            if REGISTER_START < r["since"] < since and r["name"] and not g.shell(n) and (days(r["created"], r["since"]) or 0) >= ESTABLISHED and (not above or any(map(g.shell, above))):
                out.append((r["since"], g, n, next((nice(o["owner"]) for o in g.owners[n] if o["since"] == r["since"]), "not shown")))
    return sorted(out, key=lambda x: (x[0], x[2]), reverse=True)


def owned(rows):
    """The list on the firm's website, as it is written there."""
    return ["", f"## Its companies: {len(rows)}", "", "The list on its website.", ""] + [f"- {r['company']}" + (f" (FKA {r['formerly']})" if r["formerly"] else "") for r in rows]


def band(f):
    return next((name for name, least, _ in BANDS if f["gbp_m"] >= least), NO_SIZE) if f["gbp_m"] is not None else NO_SIZE


def large(f):
    return band(f) == "Large"


def money(f):
    return f"{f['size']} {f['fund']}" + (f" ({f['closed']})" if f["closed"] else "") if f["size"] else "no fund size"


def split(f, groups):
    """(main field, the two biggest with their shares)"""
    shares, _ = sectors.mix([([r["field"] for r in g.rows.values()], any(map(g.shell, g.rows))) for g in groups])
    own = sectors.main_field([([r["field"] for r in g.rows.values()], any(map(g.shell, g.rows))) for g in groups])
    return f["invests_in"] or own, ", ".join(f"{name} {share:.0%}" for name, share in shares[:2])


def buying(groups):
    return [d for g in groups for d in g.bought if d["gave_up_control"] in ("people", "a company")]


def label(f, groups, today, announced=()):
    if large(f):
        return "Companies only"
    bought = buying(groups)
    waiting = any(g.waiting for g in groups)
    people = has_people(f) or any(DATA_JOB.search(s["what"]) for g in groups for s in g.jobs)
    if people and (bought or waiting or announced):
        return "Active in data"
    if len(bought) >= 3 or any(days(d["date"], today) <= RECENT for d in [*announced, *(d for d in bought if d["kind"] == "new investment")]):
        return "Busy buying"
    return "May buy soon" if waiting else "Quiet"


def has_people(f):
    return f["data_people"] not in ("", "none found")


def shared(f, groups, own):
    """Joint ventures: companies with a second owner from outside the firm. [(group, company number, partner)], one per partner."""
    brand, found = f["name"].split()[0].lower(), {}
    for g in groups:
        for n, r in g.rows.items():
            now = [o for o in g.owners[n] if not o["ended"]]
            inside = [o for o in now if o["owner_number"] in own or o["owner_number"] in g.rows]
            first = nice(r["name"]).split(" ")[0].lower()          # an owner with the same first word is the company's own parent
            outside = [o for o in now if o not in inside and brand not in o["owner"].lower() and not NOT_A_PARTNER.search(o["owner"])
                       and not SHELL.search(o["owner"]) and o["owner"].split(" ")[0].lower() != first]
            if inside and outside and r["name"] and not PLUMBING.search(r["name"]) and not NOT_A_PARTNER.search(r["name"]):
                key = re.sub(r"\W", "", nice(outside[0]["owner"]).lower())
                if key not in found or (r["since"], n) < (found[key][0].rows[found[key][1]]["since"], found[key][1]):
                    found[key] = (g, n, nice(outside[0]["owner"]))
    return sorted(found.values(), key=lambda x: nice(x[0].rows[x[1]]["name"]))


def firm_why(f, groups, today, announced=()):
    """What the firm has been doing: [(points, reason)]."""
    out = []
    if has_people(f):
        out.append((3, "has " + f["data_people"]))
    backed = buying(groups)
    if backed:
        out.append((min(1 + len(backed) // 4, 4), f"{plural(len(backed), 'backed-up purchase')} in 12 months"))
    new = [d for d in backed if d["kind"] == "new investment" and days(d["date"], today) <= RECENT]
    if new:
        out.append((min(2 * len(new), 4), f"{plural(len(new), 'new investment')} in 6 months"))
    for a in announced:
        if days(a["date"], today) <= RECENT:
            out.append((2, f"{a['what']} ({day(a['date'])})"))
    waiting = sum(bool(g.waiting) for g in groups)
    if waiting:
        out.append((min(waiting, 2), f"{plural(waiting, 'new shell')} with nothing bought yet"))
    jobs = {g.name for g in groups for s in g.jobs if DATA_JOB.search(s["what"])}
    if jobs:
        out.append((2, "data job ad at " + ", ".join(sorted(jobs))))
    return out


UNKNOWN = "not looked up yet"
HIDDEN = "The register shows only part of this firm, so there is probably more"


def page(f, groups, own, unclear, runs, announced=(), portfolio=(), checked_tree="", checked_buys=()):
    since, built = runs["since"], runs["built"]
    active = sorted((g for g in groups if g.deals or g.jobs), key=lambda g: (-g.points, g.name))
    bought = [d for g in groups for d in g.bought]
    checked = len(buying(groups))
    kinds = [plural(sum(d["kind"] == k for d in bought), what) for k, what in (("new investment", "new investment"), ("add-on", "add-on"), ("bought, group unclear", "direct purchase"))
             if any(d["kind"] == k for d in bought)]
    is_pe = f["status"] == "confirmed PE"
    out = [f"# {f['name']}", "", " · ".join(x for x in ("**Private equity firm**" if is_pe else "**Not a private equity firm**, followed for information only",
                                                           f"**{label(f, groups, built, announced)}**" if is_pe else "", "watched" if f["watch"] == "yes" else "", f["website"]) if x), ""]
    if is_pe:
        main, parts = split(f, groups)
        size = f"{band(f)}: {money(f)}" if f["size"] else NO_SIZE
        who = "its companies and joint ventures" if large(f) else "the firm and its companies" if f["size"] else "nothing for now"
        out += [f"- **Size:** {size}" + (f". {f['size_note']}" if f["size_note"] else "") + (f" ([source]({f['source'] if '://' in f['source'] else 'https://' + f['source']}))" if f["source"] else ""),
                f"- **Invests in:** {main}" + (f". It says: {f['says'][0].lower() + f['says'][1:] if f['says'][1:2].islower() else f['says']}" if f["says"] else ""),
                f"- **Its companies, by industry code:** {parts or 'not known'}",
                f"- **Data or AI people of its own:** {f['data_people'] or UNKNOWN}",
                f"- **Where to look:** {who}", ""]
    known = {d["number"] for d in bought}
    mine = [r for r in checked_buys if r["number"] not in known]
    before = [x for x in earlier(groups, since) if x[2] not in {r["number"] for r in mine}]
    older = sorted([(d, nice(g.rows[n]["name"]), n, who, "") for d, g, n, who in before] + [(r["date"], r["company"], r["number"], r["bought_by"], r["now"]) for r in mine], key=lambda x: (x[0], x[2]), reverse=True)
    total = len(bought) + len(older)
    recent = len(bought) + sum(x[0] >= since for x in older)
    last = max([(d["date"], nice(d["company"])) for d in bought] + [x[:2] for x in older], default=None)
    out += [f"**{plural(total, 'purchase')}** found in {'the filings of its UK companies' if mine else 'its structure'}" + (f", the latest on {day(last[0])} ({last[1]}). In the past 12 months: {recent}" + (f" ({', '.join(kinds)})" if bought else "") if last else "") + "."]
    if f["note"]:
        out += ["", f["note"].rstrip(".") + "."]
    reasons = firm_why(f, groups, built, announced)
    out += ["", "## Activity", ""] + ([f"- {w[0].upper() + w[1:]}" for _, w in reasons] or ["- Nothing in the register right now"]) + ([f"- {HIDDEN}"] if unclear else [])
    out += ["", "## How it buys", ""] + [f"- {h}" for h in habits(groups, own)]
    if older or bought:
        out += ["- Who did the buying each time is under Purchases"]
    looks = [[f"[{g.name}]({REGISTER}{g.main['number']})", g.sector, "; ".join(r for _, r in g.reasons)] for g in active if g.points][:10]
    looks += [[f"[{nice(g.waiting[0]['company'])}]({REGISTER}{g.waiting[0]['number']})", "new shell", f"set up {day(g.waiting[0]['date'])}, nothing bought yet"] for g in active if g.waiting]
    if looks:
        out += ["", "## Companies worth a look", "", table(["Company", "Business", "Why"], looks)]
    joint = shared(f, groups, own) if large(f) else []
    if joint:
        out += ["", "## Joint ventures", "", "Companies with a second owner from outside the firm.", "", table(["Company", "Business", "Other owner"], [joint_row(*x) for x in joint])]
    trees = [g for g in (active if len(groups) > 8 else sorted(groups, key=lambda g: (-g.points, g.name))) if len(g.rows) > 1 or len(groups) <= 8][:8 if len(groups) <= 8 else 5]
    if checked_tree:
        out += ["", "## Structure", "", checked_tree.strip()]
    elif trees:
        out += ["", "## Structure", "", "```", f["name"]] + [line for g in trees for line in g.tree()] + ["```"]
    if bought:
        out += ["", "## Purchases", "", table(["Date", "Company", "Kind", "Bought by", "Gave up control"], [[day(d["date"]), nice(d["company"]), d["kind"], nice(d["buyer"]), d["gave_up_control"]]
                for d in sorted(bought, key=lambda d: d["date"], reverse=True)])]
    if older:
        when = "Checked by hand against the filings." if mine else f"Before {day(since)}" + (f": the latest {MOST} of {len(older)}." if len(older) > MOST else ".")
        rows = [[day(d), f"[{name}]({REGISTER}{n})", who, now] for d, name, n, who, now in (older if mine else older[:MOST])]
        out += ["", "## Earlier purchases" if bought else "## Purchases", "", when, "",
                table(["Date", "Company", "Bought by", "Now"], rows) if mine else table(["Date", "Company", "Bought by"], [r[:3] for r in rows])]
    jobs = sorted({(s["date"], nice(s["company"]), s["what"], s["link"]) for g in groups for s in g.jobs}, reverse=True)
    if jobs:
        out += ["", "## Job ads", ""] + [f"- {day(d)}: [{w}]({u}), {c}" for d, c, w, u in jobs]
    if portfolio:
        out += owned(portfolio)
    out += ["", "## How sure", ""] + ([f"- How we know it's private equity: {f['evidence'] or UNKNOWN}"] if f["status"] == "confirmed PE" else [])
    out += [f"- Purchases backed up by someone else giving up control: {checked} of {len(bought)}"] if bought else []
    if unclear:
        out += [f"- Entities linked by inference, not by name: {unclear}"]
    out += [f"- Register of {day(built)}, purchases since {day(since)}. Stakes of 25% or less don't show"]
    return "\n".join(out) + "\n\n"


def joint_row(g, n, partner):
    return [f"[{nice(g.rows[n]['name'])}]({REGISTER}{n})", g.rows[n]["sector"] or "not stated", partner]


def top(runs, title):
    return [f"# {title}", "", f"Written {day(runs['built'])} by `pe/pages.py`. Don't edit this page: notes go on each firm's page.", ""]


def index(ranked, runs):
    """The firms: by fund size, then by what they invest in, then by label."""
    today, order = runs["built"], list(LABELS)
    bands = {}
    for f, groups, reasons, unclear, announced, _ in ranked:
        main, parts = split(f, groups)
        points = sum(p for p, _ in reasons)
        bands.setdefault(band(f), []).append((f, main, parts, label(f, groups, today, announced), points, "; ".join(w for _, w in reasons) + (". " + HIDDEN if unclear else "")))
    names = [(n, what) for n, _, what in BANDS]
    out = top(runs, "The private equity firms") + [
        "Sorted by the size of the latest fund, then by what the firm invests in. See also [their companies](companies.md) and [names to review](to-review.md).", "",
        "Firms are read in two ways:", "",
        "1. **Firms up to £5bn.** Both the firm and its companies are of interest. ★ marks the ones used as the model.",
        "2. **Larger firms.** Look at [its companies and joint ventures](companies.md) instead.", "",
        table(["Size", "Latest fund", "Firms", "With data or AI people", "Where to look"],
              [[n, what, len(bands.get(n, [])), sum(has_people(x[0]) for x in bands.get(n, [])), "Their companies and joint ventures" if n == "Large" else "The firm and its companies"] for n, what in names]
              + [[NO_SIZE, "not published", len(bands.get(NO_SIZE, [])), sum(has_people(x[0]) for x in bands.get(NO_SIZE, [])), "Nothing for now"]]), "",
        "Labels: " + "; ".join(f"**{k}**: {v}" for k, v in LABELS.items()) + ".", ""]
    for n, what in names:
        rows = bands.get(n, [])
        if not rows:
            continue
        many = {}
        for x in rows:
            many[x[1]] = many.get(x[1], 0) + 1
        rows.sort(key=lambda x: (x[1] == sectors.SEVERAL, -many[x[1]], x[1], order.index(x[3]), -x[4], x[0]["name"]))
        out += [f"## {n}: {what}", ""]
        shown, lines = "", []
        for f, main, parts, state, _, why in rows:
            lines.append([f"**{main}**" if main != shown else "", link(f["name"]) + (" ★" if f["model"] == "yes" else ""), money(f), state, why or "nothing in the register right now", parts if main == sectors.SEVERAL else ""])
            shown = main
        out += [table(["Invests in", "Firm", "Latest fund", "Label", "Why", "Biggest sectors"], lines), ""]
    if NO_SIZE in bands:
        out += [f"## {NO_SIZE}", "", "No fund size is published, so there is no quick way to tell how big they are.", "",
                table(["Firm", "Why there is no size", "Biggest sectors", "Label"], [[link(f["name"]), f["size_note"], parts, state] for f, _, parts, state, *_ in sorted(bands[NO_SIZE], key=lambda x: x[0]["name"])]), ""]
    return "\n".join(out + ["Amounts in £ that decide the size are rounded conversions. Sizes come from search summaries of fund reports; the source is on each firm's page. The sector is what the firm says; otherwise the field of at least 40% of its investments.", ""])


def companies(ranked, runs):
    """Who they own: the companies of firms up to LARGE, then those of larger ones."""
    def rows(wanted, most):
        gs = [(g, f) for f, groups, *_ in ranked if wanted(f) for g in groups if g.points >= 2]
        gs.sort(key=lambda x: x[0].bought[0]["date"] if x[0].bought else "", reverse=True)
        gs.sort(key=lambda x: -x[0].points)
        return [[f"[{g.name}]({REGISTER}{g.main['number']})", g.sector, link(f["name"]), "; ".join(r for _, r in g.reasons)] for g, f in gs[:most]]
    head = ["Company", "Business", "Owner", "Why"]
    out = top(runs, "Their companies") + ["Firms without a fund size are left out. Back to [the firms](firms-by-size.md).", "",
           "## Owned by firms up to £5bn", "", "The 40 most active.", "", table(head, rows(lambda f: f["size"] and not large(f), 40)), "",
           "## Owned by large firms", "", "The 20 most active.", "", table(head, rows(large, 20)), "",
           "## Joint ventures of large firms", "", "A company with a second owner from outside the firm often has its own management. This list shows ownership only, not activity.", ""]
    for f, groups, _, _, _, own in ranked:
        joint = shared(f, groups, own) if large(f) else []
        if joint:
            out += [f"### {f['name']}", "", table(["Company", "Business", "Other owner"], [joint_row(*x) for x in joint]), ""]
    return "\n".join(out + ["Order: a data job ad 3; companies bought 1 each (up to 3); a new investment 2 if under six months old, otherwise 1.", ""])


def review(others, left, runs):
    busy = [f for f in others if f["bought_12m"] >= ENOUGH]
    return "\n".join(top(runs, "Are these private equity?") + [f"Found by their buying pattern, not decided yet. Only names with {ENOUGH} or more purchases in 12 months are listed; {len(others) - len(busy)} with fewer are left out and come back if they buy more.", "",
                     table(["Name", "Purchases in 12 months"], [[f["name"], f["bought_12m"]] for f in busy]) if busy else "Nothing to review.", "",
                     "## Decided: leave these", "", "They don't need another look. To change one, edit its row in `inputs/firms.csv`.", "",
                     table(["Name", "Why"], [[f["name"], f["note"]] for f in left]) if left else "None yet.", ""])


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def link(name):
    return f"[{name}](../funds/{slug(name)}.md)"


def save(path, facts):
    """Replace the facts and keep the notes. An old page without the notes heading is left alone."""
    notes = NOTES + "\n\n"
    if path.is_file():
        old = path.read_text()
        if NOTES not in old:
            print(f"{path.name} has no '{NOTES}' heading, so it was left as it is.")
            return
        notes = old[old.index(NOTES):]
        if old == facts + notes:
            return
    new = path.with_suffix(".new")
    new.write_text(facts + notes)
    new.replace(path)


def reword(text, words):
    for old, new in words.items():
        text = text.replace(old, new)
    return text


def write(db, folder, wording=None, structure=None, purchases=None):
    """wording is an optional JSON file of {phrase here: phrase I prefer}, used on the facts and never on the notes.
    structure is an optional folder of <firm>.md files: a structure checked by hand, shown instead of the one drawn from the register.
    purchases is an optional folder of <firm>.csv files: purchases checked by hand, shown with any others the register has."""
    words = json.loads(wording.read_text()) if wording and wording.is_file() else {}
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    read = lambda q: [dict(r) for r in con.execute(q)]  # noqa: E731
    by = {}
    for t, q in (("holdings", "select * from holdings where link = 'register'"), ("owners", "select * from owners"), ("deals", "select * from deals"),
                 ("signals", "select * from signals"), ("vehicles", "select * from vehicles"), ("portfolio", "select * from portfolio")):
        by[t] = defaultdict(list)
        for r in read(q):
            by[t][r["firm"]].append(r)
    firms, runs = read("select * from firms"), read("select * from runs")[0]
    con.close()
    for part in ("funds", "doc"):
        (folder / part).mkdir(parents=True, exist_ok=True)
    ranked = []
    for f in firms:
        name = f["name"]
        if f["status"] not in ("confirmed PE", "monitor only"):
            continue
        rows, owners = defaultdict(list), defaultdict(list)
        for h in by["holdings"][name]:
            rows[h["investment"]].append(h)
        for o in by["owners"][name]:
            owners[o["number"]].append(o)
        groups = [Group(name, r, owners, by["deals"][name], by["signals"][name], runs["built"]) for r in rows.values()]
        own = {v["number"] for v in by["vehicles"][name]}
        announced = [s for s in by["signals"][name] if s["kind"] == "announced deal"]
        unclear = sum(v["link"] == "inferred" for v in by["vehicles"][name])
        mine = structure / f"{slug(name)}.md" if structure else None
        checked_tree = mine.read_text() if mine and mine.is_file() else ""
        listed = purchases / f"{slug(name)}.csv" if purchases else None
        checked_buys = list(csv.DictReader(listed.read_text().splitlines())) if listed and listed.is_file() else []
        save(folder / "funds" / f"{slug(name)}.md", reword(page(f, groups, own, unclear, runs, announced, by["portfolio"][name], checked_tree, checked_buys), words))
        if f["status"] == "confirmed PE":
            ranked.append((f, groups, firm_why(f, groups, runs["built"], announced), unclear, announced, own))
    ranked.sort(key=lambda x: (-sum(p for p, _ in x[2]), x[0]["name"]))
    others = sorted((f for f in firms if f["status"] == "candidate"), key=lambda f: -f["bought_12m"])
    for file, text in (("firms-by-size.md", index(ranked, runs)), ("companies.md", companies(ranked, runs)), ("to-review.md", review(others, [f for f in firms if f["status"] == "rejected"], runs))):
        (folder / "doc" / file).write_text(reword(text, words))
    print(f"{len(ranked)} firm pages and three lists written")


if __name__ == "__main__":
    here = Path(__file__).resolve().parent / "private"
    write(here / "data" / "pe.db", here / "profiles", here / "rules" / "wording.json", here / "inputs" / "structure", here / "inputs" / "purchases")
