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


# A sentence can start with a digit or a currency sign: "We cannot offer a refund.
# 2 December 2026 was the delivery date." is two sentences, and quoting the first
# one is honest. Missing that boundary refused a true quote.
_SENTENCE_BREAK = re.compile(r'(?<=[.!?])\s+(?=[A-Z"\u201c(0-9$])')


def plural(count, singular, plural_form=None):
    """1 day, 2 days. A generated count is never printed without this."""
    try:
        number = int(count)
    except (TypeError, ValueError):
        return singular
    return singular if number == 1 else (plural_form or singular + "s")


def sentences(text):
    """Split a document into sentences. A quote must be one of these whole."""
    body = norm(text)
    if not body:
        return []
    return [part.strip() for part in _SENTENCE_BREAK.split(body) if part.strip()]


def is_whole_sentence(quote, source):
    """True only when the quote is a complete sentence of the source, start to end.

    Length is not the property that matters. A fragment that happens to sit inside
    a sentence can invert its meaning ("cannot offer a refund because the item was
    delivered as described" is the opposite of the sentence it was cut from), so a
    quote is admitted only when it is one whole sentence and nothing less.
    """
    quoted = sentences(quote)
    if not quoted:
        return False
    whole = sentences(source)
    width = len(quoted)
    for start in range(0, len(whole) - width + 1):
        if [norm(part) for part in whole[start:start + width]] == [norm(part) for part in quoted]:
            return True
    return False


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
