"""Work out what a firm owns and when each company came under it, from ownership records. No network, no files.

An ownership record is (company, owner name, owner number, since, ended). Dates are ISO text; ended is "" while it lasts.

How a deal is recognised:
- a company comes under a firm on the first day an unbroken chain of owners links the two
- a company that already existed when that happened was bought; one created around then is a shell set up for the deal
- only the top company of what was bought counts, not each of its subsidiaries
- bought into a group the firm already had: an add-on. Otherwise: a new investment
- some companies name the firm itself as owner, not the group they joined. With no buyer in sight the kind is left unclear
- a move between two owners of the same firm changes nothing, because the first day stays the same
"""
import collections
import datetime as dt
import heapq
import re

ESTABLISHED = 365       # days a company must have existed before it came in, to count as bought rather than set up
SAME_DEAL = 120         # shells usually appear within this many days of the purchase
CAME_ALONG = 40         # a subsidiary that shows up within this many days of its parent came with it; later, it was bought separately
SHELL = re.compile(r"\b(bidco|midco|topco|holdco|newco|finco)\b", re.I)     # names given to companies made for a deal
SHELL_AGE = 1095        # shell companies are sometimes bought ready-made, so such a name counts as a shell for longer
IN_HOUSE = re.compile(r"\b(nominees?|gp|general partner|limited partnership|founder partner|carried interest)\b", re.I)   # a firm's own plumbing
PARTNERSHIP = re.compile(r"^(OC|SO|LP|SL|NC|NL|OE)")
Record = collections.namedtuple("Record", "company owner number since ended")


def days(a, b):
    """Days from a to b; None if either is unknown."""
    try:
        return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
    except ValueError:
        return None


class Register:
    """The records, indexed by owner. `companies` is {number: (name, created, [industry codes])} for live companies."""

    def __init__(self, records, companies):
        self.records, self.companies = records, companies
        self.down = collections.defaultdict(list)
        self.up = collections.defaultdict(list)
        self.names = {}
        for r in records:
            self.up[r.company].append(r)
            if r.number:
                self.down[r.number].append(r)
                self.names.setdefault(r.number, r.owner)

    def name(self, number):
        return self.companies[number][0] if number in self.companies else self.names.get(number, "")

    def created(self, number):
        return self.companies[number][1] if number in self.companies else ""


def trusted(register, own, p):
    """Drop numbers that mostly belong to other names: filers sometimes type the wrong company number for an owner."""
    return {n: name for n, name in own.items() if 2 * sum(bool(p.search(r.owner)) for r in register.down[n]) > len(register.down[n])}


def vehicles(register, pattern, extra=()):
    """The firm's own entities that own something: {number: name}, and every record in which one of them is the owner."""
    p = re.compile(pattern, re.I)
    own = trusted(register, {r.number: r.owner for r in register.records if r.number and p.search(r.owner)}, p)
    own.update({n: register.name(n) for n in extra})
    direct = [r for r in register.records if p.search(r.owner) or r.number in own]
    return own, direct


def came_in(register, direct):
    """{company: first day under the firm}. Follows ended ownership too, as long as the links overlap in time.

    A company is visited again when a later link lasts longer: firms often swap one of their own entities for another
    on the day a deal completes, and what joined after the swap must still be found."""
    first, reach, queue = {}, {}, [(r.since, r.ended or "9999", r.company) for r in direct]
    heapq.heapify(queue)
    while queue:
        since, until, company = heapq.heappop(queue)
        if since > until or until <= reach.get(company, ""):
            continue
        reach[company] = until
        first.setdefault(company, since)                        # the earliest comes first
        for r in register.down.get(company, ()):
            if min(until, r.ended or "9999") > reach.get(r.company, ""):
                heapq.heappush(queue, (max(since, r.since), min(until, r.ended or "9999"), r.company))
    return first


def groups(register, own, direct, pattern, limit=3000):
    """The firm's investments today: sets of companies held together.

    The firm's own entities are left out, and so are the nominees and partnerships right below them: one of those often
    holds several businesses that have nothing to do with each other."""
    p = re.compile(pattern, re.I)
    found, seen, tops = [], set(), sorted({r.company for r in direct if not r.ended})
    while tops:
        top = tops.pop(0)
        if top in seen:
            continue
        seen.add(top)
        if top in own or PARTNERSHIP.match(top) or p.search(register.name(top)) or IN_HOUSE.search(register.name(top)):
            tops += sorted(r.company for r in register.down.get(top, ()) if not r.ended)
            continue
        tree, todo = {top}, [top]
        while todo and len(tree) < limit:
            for r in register.down.get(todo.pop(), ()):
                if not r.ended and r.company not in tree and r.company not in own:
                    tree.add(r.company)
                    todo.append(r.company)
        for g in [g for g in found if g & tree]:
            tree |= g
            found.remove(g)
        found.append(tree)
    return found


def deals(register, group, first, since):
    """What came into one group on or after `since`: purchases, or shells with nothing bought yet."""
    live = {c for c in group if c in register.companies and first.get(c)}
    if not live:
        return []
    start = min(first[c] for c in live)

    def was_bought(c):
        age = days(register.created(c), first[c])
        return first[c] >= since and age is not None and age >= (SHELL_AGE if SHELL.search(register.name(c)) else ESTABLISHED)
    bought = {c for c in live if was_bought(c)}
    owners = {c: {r.number for r in register.up[c] if not r.ended} for c in live}
    together = collections.defaultdict(list)                    # same day and same buyer: one deal
    for c in bought:
        if not any(days(first[o], first[c]) <= CAME_ALONG for o in owners[c] & bought):
            buyer = sorted(owners[c] & live, key=lambda o: (register.created(o), o), reverse=True)[:1]
            together[first[c], buyer[0] if buyer else ""].append(c)
    rows = []
    for (date, buyer), companies in sorted(together.items()):
        companies.sort(key=lambda c: (register.created(c), c))  # the oldest is usually the business itself
        shells = any(c not in bought and SHELL.search(register.name(c)) for c in live)
        kind = ("add-on" if days(start, date) > SAME_DEAL else
                "new investment" if buyer or shells else "bought, group unclear")
        sellers = {r.owner for c in companies for r in register.up[c] if r.ended and abs(days(r.ended, date) or 0) <= 40}
        rows.append({"kind": kind, "company": companies[0], "also": companies[1:], "date": date, "buyer": buyer, "sellers": sorted(sellers)})
    if not rows and start >= since and any(SHELL.search(register.name(c)) for c in live):
        lowest = [c for c in live if not any(not r.ended and r.company in live for r in register.down.get(c, ()))]
        rows.append({"kind": "set up, nothing bought yet", "company": min(lowest or live, key=lambda c: (first[c], c)), "also": [],
                     "date": start, "buyer": "", "sellers": []})
    return rows
