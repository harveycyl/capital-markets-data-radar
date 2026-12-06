"""Text cleaning and PII stripping."""
import html
import re
from typing import Optional

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+44\s?\(?0?\)?|\b0)\s?\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}\b")


def clean_html(s: Optional[str]) -> str:
    """Example: clean_html("<p>A &amp; B</p>") == "A & B"."""
    s = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t\r\f\v]+", " ", html.unescape(s)).strip()


def strip_pii(s: str) -> str:
    """Example: strip_pii("jo@x.com 07700 900123") == "[email] [phone]"."""
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", s))
