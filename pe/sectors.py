#!/usr/bin/env python3
"""What a firm invests in, from the industry codes of the companies it holds. Standard library only."""
import re
from collections import Counter

SEVERAL = "Several sectors"
SILENT = {"64209", "64203", "64202", "64205", "64204", "70100", "70221", "70229", "68209", "68320", "82990", "74990", "96090", "99999"}  # holding companies and "other"
FIELDS = [(name, re.compile(codes)) for name, codes in (       # the first match counts, so the narrow ones come first
    ("Software and IT", r"5821|5829|620|631|951|26[1-3]"),
    ("Education and childcare", r"85|8891"),
    ("Healthcare", r"21|86|87|88|75|3250|266|4773|4774|4646"),
    ("Financial services and accounting", r"64|65|66|692"),
    ("Energy and environment", r"05|06|3[5-9]|712"),
    ("Construction and property", r"41|42|43|68|711|81"),
    ("Transport and wholesale", r"45|46|49|5[0-3]"),
    ("Media and telecoms", r"58|59|60|61|73|181"),
    ("Consumer and leisure", r"47|55|56|79|9|10|11|13|14|15"),
    ("Manufacturing and engineering", r"1|2|3"),
    ("Business services", r"69|7|80|82|84"))]
SHARE, LEAST = 0.4, 3      # a firm has one main field if this share of its investments, and at least this many, are in it


def field(codes):
    return next((name for c in codes if c not in SILENT for name, p in FIELDS if p.match(c)), "")


def mix(groups):
    """[(field, share)] over a firm's investments; groups is [(fields of its companies, bought through a shell?)].

    One investment is one vote. Investments without a shell count once per field, because one purchase can look like many there.
    """
    votes, loose = Counter(), set()
    for fields, shell in groups:
        named = Counter(f for f in fields if f)
        if named:
            top = min(named, key=lambda f: (-named[f], f))
            votes.update([top] if shell else [])
            loose |= set() if shell else {top}
    votes.update(loose)
    total = sum(votes.values())
    return [(f, n / total) for f, n in sorted(votes.items(), key=lambda x: (-x[1], x[0]))], votes


def main_field(groups):
    shares, votes = mix(groups)
    return shares[0][0] if shares and shares[0][1] >= SHARE and votes[shares[0][0]] >= LEAST else SEVERAL
