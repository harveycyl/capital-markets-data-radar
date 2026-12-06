"""Pure extraction functions: one Reed ad (search + details payload) -> one feature dict. No I/O."""
import html
import re
from typing import Dict, List, Optional, Tuple

from .normalise import clean_html
from .rules import load

_CONTRACT_TITLE = re.compile(r"\bcontract\b|\binterim\b|\bftc\b|\b\d+[- ]months?\b|day rate", re.I)
_REAL_STARTUP = re.compile(r"\bstart-?up(?:s)?\b(?! (?:costs|phase|of the project|date))", re.I)


def any_match(pats: List[re.Pattern], text: str) -> bool:
    return any(p.search(text) for p in pats)


def labels(groups: Dict[str, List[re.Pattern]], text: str) -> List[str]:
    """Example: labels({"a": [re.compile("x")]}, "x y") == ["a"]."""
    return [k for k, pats in groups.items() if any_match(pats, text)]


def ir35(text: str) -> str:
    """Example: ir35("Outside IR35") == "outside"; both inside and outside -> "undetermined"."""
    r = load()["ir35"]
    if any_match(r["undetermined"], text):
        return "undetermined"
    out, ins = any_match(r["outside"], text), any_match(r["inside"], text)
    if out and ins:
        return "undetermined"
    return "outside" if out else "inside" if ins else "not_stated"


def days(text: str) -> Tuple[Optional[float], Optional[float]]:
    """(working_days_pw, onsite_days_pw). Example: "2 days a week in the office" -> (None, 2.0)."""
    r = load()["days"]
    working = onsite = None
    for m in r["number"].finditer(text):
        n = float(m.group(2) or m.group(1))
        ctx = text[max(0, m.start() - 45): m.end() + 45]
        if any_match(r["onsite_context"], ctx):
            onsite = n if onsite is None else max(onsite, n)
        elif 0.5 <= n <= 5:
            working = n if working is None else min(working, n)
    return working, onsite


def day_rate(text: str, ad: dict) -> Tuple[Optional[int], Optional[int], str]:
    """(min, max, source). Example: "£600-£700 per day" -> (600, 700, "text")."""
    r = load()["rate"]
    lo_ok, hi_ok = r["api_salary_daily_range"]
    m = r["text"].search(text)
    if m:
        lo = int(m.group(1)); hi = int(m.group(2)) if m.group(2) else lo
        if lo_ok <= lo <= hi_ok:
            return lo, hi, "text"
    lo, hi = ad.get("minimumSalary"), ad.get("maximumSalary")
    stype = str(ad.get("salaryType") or "").lower()
    if lo and ("day" in stype or lo_ok <= float(lo) <= hi_ok):
        return int(lo), int(hi or lo), "api_salary"
    return None, None, "none"


def segment(text: str) -> Tuple[str, str]:
    """(segment, rule_id); first matching rule wins. Example: "a PE-backed group" -> ("pe_portco", "S03")."""
    s = load()["segment"]
    pe_ex, vc_ex = any_match(s["exclusions"]["pe"], text), any_match(s["exclusions"]["vc"], text)
    for rule in s["rules"]:
        if rule["requires_pe_any"] and not any_match(s["pe_any"], text):
            continue
        if not any_match(rule["patterns"], text):
            continue
        if rule["segment"].startswith("pe") and pe_ex and rule["id"] == "S90":
            continue
        if rule["segment"].startswith("vc") and vc_ex and rule["id"] == "S12" and not _REAL_STARTUP.search(text):
            continue
        return rule["segment"], rule["id"]
    return s["default"], ""


def employment_type(ad: dict, title: str, text: str) -> str:
    """Reed's partTime flag is often True alongside fullTime=True, so it is trusted only when fullTime is False."""
    hit_types = {jt for _, jt in ad.get("_hits", [])}
    ctype = str(ad.get("contractType") or "").lower()
    if (ad.get("partTime") is True and ad.get("fullTime") is False) or any_match(load()["days"]["part_time"], text):
        return "part_time"
    if "contract" in ctype or "temp" in ctype or _CONTRACT_TITLE.search(title):
        return "contract"
    if "perm" in ctype:
        return "permanent"
    if "contract" in hit_types:
        return "contract"
    if "permanent" in hit_types:
        return "permanent"
    return "unknown"


def extract(ad: dict) -> dict:
    """ad = merged search + details payload plus '_hits' ([query, job_type] pairs) and '_has_details'."""
    R = load()
    title = html.unescape(ad.get("jobTitle") or "")
    text = f"{title}\n{clean_html(ad.get('jobDescription'))}"
    loc = ad.get("locationName") or ""
    employer = html.unescape(ad.get("employerName") or "")
    emp = employment_type(ad, title, text)
    seg, rule = segment(text)
    work_d, onsite_d = days(text)
    rmin, rmax, rsrc = day_rate(text, ad)
    rel = R["relevance"]
    relevant = (any_match(rel["title"], title) or sum(bool(p.search(text)) for p in rel["text"]) >= rel["text_min_hits"]) \
        and not any_match(rel["noise_title"], title)
    L = R["location"]
    loc_group = "london" if any_match(L["london"], loc) else \
        "remote" if (any_match(L["remote_location"], loc) or any_match(L["remote_text"], text)) else "other"
    ymin, ymax = ad.get("yearlyMinimumSalary"), ad.get("yearlyMaximumSalary")
    return {
        "job_id": ad.get("jobId"), "title": title, "employer": employer, "location": loc, "location_group": loc_group,
        "url": ad.get("jobUrl") or f"https://www.reed.co.uk/jobs/{ad.get('jobId')}",
        "posted": ad.get("datePosted") or ad.get("date"), "expires": ad.get("expirationDate"),
        "employment": emp, "relevant": relevant, "has_details": bool(ad.get("_has_details")),
        "segment": seg, "segment_rule": rule,
        "family": "pe" if seg.startswith("pe") else "vc" if seg.startswith("vc") else "other",
        "sector": labels(R["sector"], text), "niche": labels(R["niche"], text), "track_b": labels(R["track_b"], text),
        "knowledge": labels(R["knowledge"], text), "tools": labels(R["tools"], text),
        "ir35": ir35(text) if emp in ("contract", "part_time") else "n/a",
        "working_days": work_d, "onsite_days": onsite_d,
        "part_time_text": any_match(R["days"]["part_time"], text),
        "rate_min": rmin, "rate_max": rmax, "rate_source": rsrc,
        "salary_year": ((ymin or 0) + (ymax or ymin or 0)) / 2 or None,
        "equity": any_match(R["equity"], text),
        "channel": "agency" if any_match(R["agency_hints"], employer) else "direct",
        "hidden_client": any_match(R["hidden_client"], text),
        "hits": sorted({q for q, _ in ad.get("_hits", [])}),
        "rules_version": R["version"],
        "_text": text,
    }
