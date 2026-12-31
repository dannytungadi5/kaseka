"""The case record: state, evidence, facts, and the letter each rung would file."""
import json
import os
import secrets
from datetime import datetime, timezone, timedelta

from . import gate, rail
from . import store as store_mod
from .core import iso, long_date, money, norm, parse_iso, sha256

WIB = timezone(timedelta(hours=8))

STATE_SCHEMA = "kaseka/case@1"


# A pinned clock. The worked sample is built by a script, and a script that read the
# wall clock would write a different case file on every run: the bytes in the Box
# folder could then never be the bytes the page runs. The fixture build pins both
# the clock and today's date; live cases leave them unset and read the real clock.
_CLOCK = None
_TODAY = None


def pin_clock(stamp=None, today=None):
    global _CLOCK, _TODAY
    _CLOCK = stamp
    _TODAY = today


def now_iso():
    if _CLOCK:
        return _CLOCK
    return datetime.now(WIB).replace(microsecond=0).isoformat()


def today_iso():
    if _TODAY:
        return _TODAY
    return datetime.now(WIB).date().isoformat()


def new_case_id(when=None):
    when = when or (_CLOCK and datetime.fromisoformat(_CLOCK)) or datetime.now(WIB)
    stamp = when.strftime("%Y%m%d")
    return "ksk-" + stamp + "-" + secrets.token_hex(12)


def blank_case(case_id=None, label="live", consumer_name=""):
    return {
        "schema": STATE_SCHEMA,
        "case_id": case_id or new_case_id(),
        "created_at": now_iso(),
        "label": label,
        "rail": rail.RAIL_ID,
        "rail_name": rail.RAIL_NAME,
        "error_type": None,
        "status": "open",
        "merchant": {"name": ""},
        "creditor": {"name": "", "billing_inquiry_address": ""},
        "account": {"last4": "", "instrument": "credit_card"},
        "amount": {"value": "", "currency": "USD"},
        "statement": {"date": None, "line": "", "evidence_id": None},
        "notice": {"sent_on": None, "received_on": None},
        "billing_cycle_days": rail.default_billing_cycle_days(),
        "typed": {"consumer_name": consumer_name},
        "evidence": [],
        "facts": [],
        "unverified": [],
        "rungs": [],
        "documents": [],
        "log": [],
        "model": {"mode": "template", "calls": 0, "tokens": 0, "cost_usd": "0.00", "cap": 6},
        "clock": {"mode": "real", "demo_seconds_per_rung": 60, "started_at": None},
    }


def log(case, event, detail=""):
    case.setdefault("log", []).append({"at": now_iso(), "event": event, "detail": detail})
    return case


def next_evidence_id(case):
    return "ev-%03d" % (len(case["evidence"]) + 1)


def add_evidence(case, label, text, kind="paste"):
    text = (text or "").strip()
    evidence_id = next_evidence_id(case)
    case["evidence"].append(
        {
            "id": evidence_id,
            "label": label,
            "kind": kind,
            "text": text,
            "sha256": sha256(norm(text)),
            "added_at": now_iso(),
        }
    )
    log(case, "evidence.added", f"{evidence_id} {label}")
    return evidence_id


def find_evidence(case, evidence_id):
    for item in case["evidence"]:
        if item["id"] == evidence_id:
            return item
    return None


def set_typed(case, field, value):
    case["typed"][field] = value
    return case


def set_fact(case, slot, evidence_id, quote, render=None):
    """A fact is a slot bound to an exact slice of one evidence item."""
    for fact in case["facts"]:
        if fact["slot"] == slot:
            fact.update({"evidence_id": evidence_id, "quote": quote, "render": render})
            return fact
    fact = {"slot": slot, "evidence_id": evidence_id, "quote": quote, "render": render}
    case["facts"].append(fact)
    return fact


def get_fact(case, slot):
    for fact in case["facts"]:
        if fact["slot"] == slot:
            return fact
    return None


def add_unverified(case, label, why):
    case["unverified"].append({"label": label, "why": why})
    return case


def render_slot_value(fact, spec):
    render = (spec or {}).get("render") or fact.get("render")
    quote = fact.get("quote") or ""
    if render == "currency":
        return money(quote)
    if render == "date":
        try:
            return long_date(quote)
        except Exception:
            return quote
    return quote


def resolve_slots(case, rung):
    """Every slot the rung needs, with its source, or empty when it has none."""
    slots = {}
    for name in rung["requires"]:
        spec = rail.SLOTS.get(name) or {}
        if spec.get("source") == "evidence":
            fact = get_fact(case, name)
            if fact:
                evidence = find_evidence(case, fact.get("evidence_id"))
                slots[name] = {
                    "rendered": render_slot_value(fact, spec),
                    "source": {
                        "type": "evidence",
                        "evidence_id": fact.get("evidence_id"),
                        "quote": fact.get("quote"),
                        "document": (evidence or {}).get("label"),
                    },
                }
            else:
                slots[name] = {"rendered": None, "source": {"type": "none"}}
        else:
            value = case["typed"].get(name)
            if isinstance(value, str):
                value = value.strip()
            if value:
                rendered = value
                if (spec or {}).get("render") == "date":
                    try:
                        rendered = long_date(value)
                    except Exception:
                        rendered = value
                slots[name] = {"rendered": rendered, "source": {"type": "typed", "field": name}}
            else:
                slots[name] = {"rendered": None, "source": {"type": "none"}}
    return slots


def deadlines(case):
    return rail.compute_deadlines(case)


def gate_payload(case, rung):
    slots = resolve_slots(case, rung)
    dl = deadlines(case)
    evidence = {item["id"]: item["text"] for item in case["evidence"]}
    computed = {cid: rail.render_computed(cid, dl) for cid in rail.COMPUTED}
    sentences = []
    for step in rung["plan"]:
        if step["kind"] == "template":
            source = rail.SENTENCE_TEMPLATES[step["template_id"]]
            rendered, _missing = gate.substitute(source, slots)
            sentences.append({"kind": "template", "template_id": step["template_id"], "text": rendered})
        elif step["kind"] == "quote":
            slot = slots.get(step["slot"]) or {}
            text = slot.get("rendered") or "\u2039" + step["slot"] + "\u203a"
            sentences.append(
                {
                    "kind": "quote",
                    "slot": step["slot"],
                    "evidence_id": (slot.get("source") or {}).get("evidence_id"),
                    "text": text,
                }
            )
        else:
            sentences.append(
                {"kind": "computed", "computed_id": step["computed_id"], "text": computed[step["computed_id"]]}
            )
    return {
        "rung": rung["id"],
        "sentences": sentences,
        "slots": slots,
        "evidence": evidence,
        "templates": rail.SENTENCE_TEMPLATES,
        "computed": computed,
        "declared_numbers": rail.LEGAL_FIGURES,
        "slot_specs": rail.SLOTS,
        # the dates the letter is allowed to depend on, so the gate can refuse a
        # letter that cites a document dated after the letter itself
        "dates": {
            "letter_date": rail.rung_due_on(rung, case, dl),
            "asserted": {
                "statement_date": case["statement"]["date"],
                "merchant_message_date": (case["typed"].get("merchant_message_date") or None),
            },
        },
    }


def build_letter(case, rung):
    """Assemble the letter and run the gate over it. Nothing is filed here."""
    payload = gate_payload(case, rung)
    verdict = gate.check(payload)
    return {"rung": rung["id"], "payload": payload, "verdict": verdict}


def letter_text(verdict):
    return verdict["rendered"] + "\n"


def plan_rungs(case):
    """Recompute the ladder from case state. Dates come from the regulation."""
    dl = deadlines(case)
    plan = []
    for rung in rail.RUNGS:
        entry = {
            "id": rung["id"],
            "seq": rung["seq"],
            "name": rung["name"],
            "kind": rung["kind"],
            "citation": rung["citation"],
            "due_on": rail.rung_due_on(rung, case, dl),
            "document": rung["document"],
            "requires": rung["requires"],
            "status": "due",
            "filed_at": None,
            "blocked_by": [],
            "gate_codes": [],
        }
        for existing in case.get("rungs", []):
            if existing["id"] == entry["id"]:
                entry["status"] = existing["status"]
                entry["filed_at"] = existing["filed_at"]
                entry["blocked_by"] = existing["blocked_by"]
                entry["gate_codes"] = existing["gate_codes"]
        plan.append(entry)
    case["rungs"] = plan
    case["deadlines"] = dl
    case["next_action_at"] = next((r["due_on"] for r in plan if r["status"] in ("due", "blocked")), None)
    return plan


def save(store, case):
    """Evidence first, state last.

    A state that names evidence which was never written is a lie, and the folder
    would hold it forever. Identical bytes are a no-op; different bytes are
    refused here, before anything about the case changes.
    """
    for item in case["evidence"]:
        try:
            store.write_evidence(
                case["case_id"],
                item["id"],
                item["text"],
                {"label": item["label"], "kind": item["kind"], "sha256": item["sha256"]},
            )
        except store_mod.OverwriteRefused as error:
            raise store_mod.OverwriteRefused(
                "evidence %s is already filed with different bytes; nothing was written"
                % item["id"]
            ) from error
    store.write_state(case["case_id"], case)
    return case


def load(store, case_id):
    return store.read_state(case_id)


def public_view(case):
    """What the case page needs. Card digits never leave the last four."""
    view = json.loads(json.dumps(case))
    view["evidence"] = [
        {"id": e["id"], "label": e["label"], "kind": e["kind"], "chars": len(e["text"]), "sha256": e["sha256"]}
        for e in case["evidence"]
    ]
    return view
