"""Load rules/reed_rules_vN.json and compile every pattern once. Fails fast on a bad regex."""
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

RULES_DIR = Path(__file__).resolve().parents[2] / "rules"
DEFAULT = RULES_DIR / "reed_rules_v1.json"


def _c(patterns: List[str]) -> List[re.Pattern]:
    return [re.compile(p, re.I) for p in patterns]


def _group(d: Dict[str, List[str]]) -> Dict[str, List[re.Pattern]]:
    return {k: _c(v) for k, v in d.items()}


@lru_cache(maxsize=None)
def load(path: str = str(DEFAULT)) -> Dict[str, Any]:
    """Example: load()["tools"]["databricks"][0].search("Azure Databricks") is truthy."""
    raw = json.loads(Path(path).read_text())
    seg = raw["segment"]
    return {
        "version": raw["version"],
        "relevance": {"title": _c(raw["relevance"]["title"]), "text": _c(raw["relevance"]["text"]),
                      "text_min_hits": raw["relevance"]["text_min_hits"], "noise_title": _c(raw["relevance"]["noise_title"])},
        "ir35": _group(raw["ir35"]),
        "days": {"number": re.compile(raw["days"]["number"], re.I), "onsite_context": _c(raw["days"]["onsite_context"]),
                 "working_context": _c(raw["days"]["working_context"]), "part_time": _c(raw["days"]["part_time"])},
        "rate": {"text": re.compile(raw["rate"]["text"], re.I), "api_salary_daily_range": tuple(raw["rate"]["api_salary_daily_range"])},
        "location": _group(raw["location"]),
        "hidden_client": _c(raw["hidden_client"]),
        "equity": _c(raw["equity"]),
        "tools": _group(raw["tools"]),
        "segment": {"pe_any": _c(seg["pe_any"]), "exclusions": _group(seg["exclusions"]), "default": seg["default"],
                    "rules": [{**r, "patterns": _c(r["patterns"])} for r in seg["rules"]]},
        "sector": _group(raw["sector"]),
        "niche": _group(raw["niche"]),
        "track_b": _group(raw["track_b"]),
        "knowledge": _group(raw["knowledge"]),
        "finance_knowledge": set(raw["finance_knowledge"]),
        "agency_hints": _c(raw["agency_hints"]),
    }
