"""Paste-only intake.

No upload, no screenshot, no OCR. The user pastes the statement line and the
merchant's reply, then types the few facts a letter has to carry. Everything the
agent knows about the case comes from one of those two places, and every figure it
will print is bound to an exact slice of one of them.

Extraction is deterministic. A model may later help fill the same fields, but the
product runs to a filed case with no model at all, so nothing here waits on one.
"""
import re

from . import case as case_mod
from .core import add_days, iso, norm, numbers_in, parse_iso

_MONEY = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})(?![\d])")
_MMDD = re.compile(r"^(\d{2})/(\d{2})\b")
_WINDOW_DAYS = 60  # 12 CFR 1026.13(b)(1)

REFUSALS = {
    "NOT_CREDIT": {
        "message": "This rail only carries a credit card. A debit or prepaid card is a different regulation, and filing it here would be wrong.",
        "citation": "12 CFR 1026.13(i); 12 CFR 1005.11 for Regulation E",
    },
    "LATE_NOTICE": {
        "message": "The 60-day window on this statement has closed, so a billing error notice under this rail would arrive late and would not start the clock.",
        "citation": "12 CFR 1026.13(b)(1)",
    },
    "AMOUNT_MISMATCH": {
        "message": "The amount typed and the amount on the statement line are not the same figure. One of them is wrong, and a letter that carries the wrong figure is worse than no letter.",
        "citation": "12 CFR 1026.13(b)(3)",
    },
    "NO_STATEMENT_LINE": {
        "message": "Without the statement line there is no evidence for the charge, so no letter can be built from it.",
        "citation": "12 CFR 1026.13(b)(3)",
    },
    "NO_MERCHANT_REPLY": {
        "message": "Without the merchant's reply, the refusal has no source. Paste it exactly as they wrote it.",
        "citation": "12 CFR 1026.13(b)(3)",
    },
    "BAD_DATES": {
        "message": "The statement date or the notice date is not a date I can read.",
        "citation": "",
    },
}


def slice_for_slot(slot, text):
    """The smallest exact slice of a pasted document that a slot can stand on."""
    if slot == "amount":
        parsed = parse_statement_line(text)
        if parsed["amount"]:
            return parsed["amount"]
    return (text or "").strip()


def refusal(code, detail=""):
    spec = REFUSALS[code]
    return {
        "ok": False,
        "code": code,
        "message": spec["message"],
        "citation": spec["citation"],
        "detail": detail,
    }


def _title_case(name):
    """A statement line is printed in capitals; a name in a letter is not shouted."""
    words = []
    for word in str(name or "").split():
        if re.search(r"[0-9&']", word):
            words.append(word)                 # 7-ELEVEN, AT&T: as printed
        elif len(word) <= 2:
            words.append(word.upper())         # an initialism, not a name
        else:
            words.append(word[:1].upper() + word[1:].lower())
    return " ".join(words)


def parse_statement_line(line):
    """Pull the amount and the leading MM/DD off a pasted statement line."""
    line = norm(line)
    out = {"line": line, "amount": None, "mmdd": None, "descriptor": None}
    match = _MMDD.match(line)
    if match:
        out["mmdd"] = f"{match.group(1)}/{match.group(2)}"
    amounts = _MONEY.findall(line)
    if amounts:
        out["amount"] = amounts[-1]
    if out["mmdd"]:
        rest = line[len(out["mmdd"]):].strip()
    else:
        rest = line
    # a statement line reads MERCHANT [CITY] STORE# ... : the merchant is what sits before
    # the store marker, and the token right after it is the city, not part of the name
    store = re.search(r"#\S+", rest)
    if store:
        # the name is what precedes the store marker; the city, the state and the product
        # words that follow it are not part of the merchant
        rest = rest[: store.start()]
    rest = _MONEY.sub("", rest)
    rest = re.sub(r"#\S+", "", rest)
    rest = re.sub(r"\b[A-Z]{2}\b", "", rest)
    tokens = [t for t in rest.split() if t]
    # nothing merchant-shaped in the line means no merchant: a guess in a statement slot is
    # worse than an empty one, because the gate would print it as though the line said it.
    # A statement line carries a transaction date, an amount and a store marker; a paste
    # with fewer than two of the three is not a statement line.
    signals = (1 if out["mmdd"] else 0) + (1 if out["amount"] else 0) + (1 if store else 0)
    named = [t for t in tokens if re.search(r"[A-Za-z]{2,}", t)]
    letters = re.sub(r"[^A-Za-z]", "", " ".join(named))
    if signals >= 2 and len(letters) >= 4:
        out["descriptor"] = _title_case(" ".join(named[:4]))
    return out


def run(fields, store, label="live", allow_model=False, partial=False, case_id=None):
    """Take the form, return a filed case or a refusal. No letter is written here."""
    fields = {k: (v.strip() if isinstance(v, str) else v) for k, v in (fields or {}).items()}

    instrument = (fields.get("instrument") or "credit").lower()
    if instrument not in ("credit", "credit_card"):
        return refusal("NOT_CREDIT", f"instrument={instrument}")

    statement_line = norm(fields.get("statement_line"))
    merchant_message = (fields.get("merchant_message") or "").strip()
    if not statement_line and not partial:
        return refusal("NO_STATEMENT_LINE")
    if not merchant_message:
        return refusal("NO_MERCHANT_REPLY")

    parsed = parse_statement_line(statement_line)
    if not parsed["amount"] and not partial:
        return refusal("NO_STATEMENT_LINE", "no amount on the pasted line")
    if partial:
        parsed["amount"] = norm(fields.get("amount")).replace("$", "").replace(",", "") or None
        parsed["mmdd"] = None

    typed_amount = norm(fields.get("amount")) or parsed["amount"] or ""
    typed_amount = typed_amount.replace("$", "").replace(",", "")
    if parsed["amount"] and typed_amount != parsed["amount"].replace(",", ""):
        return refusal(
            "AMOUNT_MISMATCH",
            f"typed {typed_amount} against statement line {parsed['amount']}",
        )

    try:
        statement_date = parse_iso(fields.get("statement_date"))
    except Exception:
        return refusal("BAD_DATES", "statement_date")

    notice_raw = fields.get("notice_sent")
    try:
        notice_date = parse_iso(notice_raw) if notice_raw else parse_iso(fields.get("today") or iso_today())
    except Exception:
        return refusal("BAD_DATES", "notice_sent")

    if parsed["mmdd"]:
        expected = statement_date.strftime("%m/%d")
        if parsed["mmdd"] != expected:
            return refusal(
                "BAD_DATES",
                f"statement line says {parsed['mmdd']}, the date typed is {expected}",
            )

    window_closes = add_days(statement_date, _WINDOW_DAYS)
    if notice_date > window_closes:
        return refusal("LATE_NOTICE", f"window closed {iso(window_closes)}, notice dated {iso(notice_date)}")

    record = case_mod.blank_case(case_id=case_id, label=label, consumer_name=fields.get("consumer_name", ""))
    record["account"]["instrument"] = "credit_card"
    record["account"]["last4"] = norm(fields.get("account_last4"))
    record["merchant"]["name"] = norm(fields.get("merchant_name")) or (parsed["descriptor"] or "")
    record["creditor"]["name"] = norm(fields.get("creditor_name"))
    record["creditor"]["billing_inquiry_address"] = norm(fields.get("billing_inquiry_address"))
    record["amount"]["value"] = (parsed["amount"] or "").replace(",", "")
    record["statement"]["date"] = iso(statement_date)
    record["statement"]["line"] = statement_line
    record["notice"]["sent_on"] = iso(notice_date)
    record["notice"]["received_on"] = norm(fields.get("notice_received")) or None
    record["error_type"] = fields.get("error_type") or "not_delivered"

    for name in (
        "consumer_name",
        "consumer_address",
        "creditor_name",
        "merchant_name",
        "account_last4",
        "billing_inquiry_address",
        "statement_date",
        "merchant_message_date",
        "notice_sent",
        "ack_status",
    ):
        if fields.get(name):
            record["typed"][name] = norm(fields[name])
    record["typed"]["statement_date"] = iso(statement_date)
    record["typed"]["notice_sent"] = iso(notice_date)

    if statement_line:
        statement_ev = case_mod.add_evidence(record, "statement line", statement_line, kind="statement")
        record["statement"]["evidence_id"] = statement_ev
        case_mod.set_fact(record, "amount", statement_ev, parsed["amount"], render="currency")
        merchant_ev = case_mod.add_evidence(record, "merchant reply", merchant_message, kind="merchant")
        case_mod.set_fact(record, "merchant_refusal", merchant_ev, merchant_message.strip(), render="verbatim")
    else:
        merchant_ev = case_mod.add_evidence(record, "merchant reply", merchant_message, kind="merchant")
        case_mod.set_fact(record, "merchant_refusal", merchant_ev, merchant_message.strip(), render="verbatim")
        case_mod.add_unverified(
            record,
            "the amount",
            "typed by the user; no statement line has been pasted, so no letter can print it",
        )

    for name in ("creditor_name", "billing_inquiry_address", "account_last4", "merchant_message_date"):
        if not record["typed"].get(name):
            case_mod.add_unverified(
                record,
                name,
                "typed by the user, not checked against a document",
            )

    case_mod.log(record, "case.opened", f"{label} case on {record['rail']}")
    case_mod.plan_rungs(record)
    case_mod.save(store, record)
    return {"ok": True, "case": record, "parsed": parsed, "window_closes": iso(window_closes)}


def iso_today():
    return case_mod.today_iso()
