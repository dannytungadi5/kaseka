"""Small shared helpers. Standard library only."""
import hashlib
import re
from datetime import date, timedelta

_WS = re.compile(r"\s+")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def norm(text):
    """Collapse whitespace so a quote compares the same after a paste."""
    return _WS.sub(" ", (text or "").strip())


def sha256(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def parse_iso(value):
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def iso(d):
    return parse_iso(d).isoformat()


def add_days(d, n):
    return parse_iso(d) + timedelta(days=int(n))


def long_date(value):
    """2 December 2026, the form a letter uses."""
    d = parse_iso(value)
    return f"{d.day} {d.strftime('%B %Y')}"


def money(value):
    """142.00 -> $142.00. Never invents a currency; the rail is US cards."""
    raw = str(value).replace("$", "").replace(",", "").strip()
    return f"${raw}"


def numbers_in(text):
    return _NUM.findall(text or "")


def digits_key(token):
    """Compare 1,026.00 and 1026.00 as the same figure."""
    return token.replace(",", "")


def overlap(a, b):
    """Share of tokens in `a` that also appear in `b`. Used to show why a sentence is unsourced."""
    ta = set(re.findall(r"[a-z0-9']+", (a or "").lower()))
    tb = set(re.findall(r"[a-z0-9']+", (b or "").lower()))
    if not ta:
        return 0.0
    return round(len(ta & tb) / len(ta), 3)
