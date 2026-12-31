"""Running the case: the ladder, the clock, the filing, the close.

One entry point does the work, `run_rung`, and both the daily automation and the
"run the next rung now" button call it. Nothing here needs a model.
"""
import os
from datetime import datetime, timedelta

from . import case as case_mod
from . import gate, rail
from .intake import slice_for_slot
from .core import iso, parse_iso


class EngineError(RuntimeError):
    pass


def _rung(rung_id):
    rung = rail.RUNG_BY_ID.get(rung_id)
    if rung is None:
        raise EngineError(f"no rung {rung_id}")
    return rung


def evaluate(case, rung_id):
    """Assemble the rung's document and gate it. Nothing is written."""
    rung = _rung(rung_id)
    letter = case_mod.build_letter(case, rung)
    verdict = letter["verdict"]
    return {"rung": rung, "letter": letter, "verdict": verdict}


def ladder_view(case, today=None):
    """Every rung with its real date, its demo offset, and where it stands."""
    today = parse_iso(today) if today else parse_iso(case_mod.today_iso())
    today = today.date() if hasattr(today, "date") else today
    dl = case_mod.deadlines(case)
    demo_seconds = int(case.get("clock", {}).get("demo_seconds_per_rung") or 60)
    out = []
    for rung in rail.RUNGS:
        due_on = rail.rung_due_on(rung, case, dl)
        existing = next((r for r in case.get("rungs", []) if r["id"] == rung["id"]), None)
        status = (existing or {}).get("status")
        if status not in ("filed", "blocked"):
            if due_on and parse_iso(due_on) <= today:
                status = "due"
            else:
                status = "upcoming"
        entry = {
            "id": rung["id"],
            "seq": rung["seq"],
            "name": rung["name"],
            "kind": rung["kind"],
            "citation": rung["citation"],
            "due_on": due_on,
            "due_label": _long(due_on),
            "status": status,
            "demo_at": _mmss((rung["seq"] - 1) * demo_seconds),
            "document": rung["document"],
            "requires": rung["requires"],
            "filed_at": (existing or {}).get("filed_at"),
            "blocked_by": (existing or {}).get("blocked_by") or [],
        }
        out.append(entry)
    return out


def _long(value):
    if not value:
        return None
    try:
        from .core import long_date

        return long_date(value)
    except Exception:
        return value


def _word(n):
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
    return words.get(n, str(n))


def _mmss(seconds):
    return "+%d:%02d" % (seconds // 60, seconds % 60)


def next_rung(case):
    for rung in rail.RUNGS:
        existing = next((r for r in case.get("rungs", []) if r["id"] == rung["id"]), None)
        if not existing or existing["status"] != "filed":
            return rung["id"]
    return None


def run_rung(case, store, rung_id=None, reason="manual", when=None):
    """The one entry point. The automation and the button both land here."""
    rung_id = rung_id or next_rung(case)
    if rung_id is None:
        return {"filed": False, "reason": "ladder complete", "rung": None}
    rung = _rung(rung_id)
    existing = next((r for r in case.get("rungs", []) if r["id"] == rung_id), None)
    if existing and existing["status"] == "filed":
        return {"filed": False, "reason": "already filed", "rung": rung_id}

    result = evaluate(case, rung_id)
    verdict = result["verdict"]
    if not verdict["accepted"]:
        _mark(case, rung_id, "blocked", blocked_by=[n["slot"] for n in verdict["needs"]], codes=verdict["codes"])
        case_mod.log(case, "rung.blocked", f"{rung_id}: {', '.join(verdict['codes'])}")
        case_mod.plan_rungs(case)
        case_mod.save(store, case)
        return {
            "filed": False,
            "reason": "gate refused",
            "rung": rung_id,
            "codes": verdict["codes"],
            "needs": verdict["needs"],
            "sentences": verdict["sentences"],
        }

    text = verdict["rendered"] + "\n"
    header = _document_header(case, rung)
    store.write_document(case["case_id"], rung["document"], header + text)
    case["documents"] = [d for d in case.get("documents", []) if d["filename"] != rung["document"]]
    case["documents"].append(
        {
            "filename": rung["document"],
            "rung": rung_id,
            "filed_at": when or case_mod.now_iso(),
            "citation": rung["citation"],
            "chars": len(text),
        }
    )
    _mark(case, rung_id, "filed", codes=[], when=when)
    case_mod.log(case, "rung.filed", f"{rung_id} -> {rung['document']} ({reason})")
    case_mod.plan_rungs(case)
    case_mod.save(store, case)
    return {"filed": True, "rung": rung_id, "document": rung["document"], "text": text, "verdict": verdict}


def _document_header(case, rung):
    lines = [
        f"Kaseka case {case['case_id']}",
        f"Document: {rung['name']} ({rung['document']})",
        f"Rail: {rail.RAIL_NAME}, {rung['citation']}",
        f"Rung date: {_long(rail.rung_due_on(rung, case, case_mod.deadlines(case))) if rung['id'] != '05-close' else _long(case['typed'].get('close_date'))}",
        "",
    ]
    return "\n".join(lines)


def _mark(case, rung_id, status, blocked_by=None, codes=None, when=None):
    for entry in case.get("rungs", []):
        if entry["id"] == rung_id:
            entry["status"] = status
            entry["blocked_by"] = blocked_by or []
            entry["gate_codes"] = codes or []
            if status == "filed":
                entry["filed_at"] = when or case_mod.now_iso()
            return
    case.setdefault("rungs", []).append(
        {
            "id": rung_id,
            "status": status,
            "blocked_by": blocked_by or [],
            "gate_codes": codes or [],
            "filed_at": case_mod.now_iso() if status == "filed" else None,
        }
    )


def add_evidence_and_rebind(case, store, slot, label, text, quote=None):
    """The refusal panel's one action: supply the missing slice, then re-gate.

    The document is stored whole. The fact binds only the slice the slot needs,
    which for an amount is the figure on the statement line, not the line itself.
    A typed slot is satisfied by the value itself, so the text goes into
    case["typed"][slot]: without that the panel's button could never fill it and
    the rung could never be run from the page.
    """
    spec = rail.SLOTS.get(slot) or {}
    evidence_id = case_mod.add_evidence(case, label, text)
    render = spec.get("render") or "verbatim"
    if quote is None:
        quote = slice_for_slot(slot, text)
    case_mod.set_fact(case, slot, evidence_id, quote, render=render)
    if spec.get("source") == "typed":
        case["typed"][slot] = (text or "").strip()
    case_mod.log(case, "evidence.added", f"{evidence_id} bound to {slot}")
    case_mod.save(store, case)
    return evidence_id


def close_case(case, store, outcome, when=None):
    case["typed"]["close_outcome"] = (outcome or "").strip().rstrip(".")
    # the close date is a day, not an instant: a filed document writes "15 December
    # 2026" like every other rung, so a timestamp handed in is cut to its date
    close_day = str(when)[:10] if when else case_mod.today_iso()
    case["typed"]["close_date"] = close_day
    result = evaluate(case, rail.CLOSE_RUNG["id"])
    verdict = result["verdict"]
    if not verdict["accepted"]:
        return {"closed": False, "codes": verdict["codes"], "needs": verdict["needs"]}
    header = _document_header(case, rail.CLOSE_RUNG)
    store.write_document(case["case_id"], rail.CLOSE_RUNG["document"], header + verdict["rendered"] + "\n")
    case["documents"].append(
        {
            "filename": rail.CLOSE_RUNG["document"],
            "rung": rail.CLOSE_RUNG["id"],
            "filed_at": when or case_mod.now_iso(),
            "citation": rail.CLOSE_RUNG["citation"],
            "chars": len(verdict["rendered"]),
        }
    )
    case["status"] = "closed"
    case_mod.log(case, "case.closed", outcome)
    case_mod.save(store, case)
    return {"closed": True, "document": rail.CLOSE_RUNG["document"]}


def reconcile(case, store):
    """On every wake: does the folder still match the state? Drift is reported, never guessed."""
    listing = store.list_folder(case["case_id"])
    on_disk = {item["name"] for item in listing if not item.get("dir")}
    expected = {d["filename"] for d in case.get("documents", [])} | {"00-case.json"}
    drift = []
    for name in sorted(expected - on_disk):
        drift.append({"kind": "missing", "name": name})
    for name in sorted(on_disk - expected):
        drift.append({"kind": "added", "name": name})
    case["last_reconcile"] = {
        "at": case_mod.now_iso(),
        "files": len(on_disk),
        "drift": drift,
    }
    return drift


def demo_clock_state(case, elapsed_seconds):
    """The accelerated demo clock: one minute per rung, labelled beside the real dates."""
    per = int(case.get("clock", {}).get("demo_seconds_per_rung") or 60)
    elapsed_seconds = max(0, int(elapsed_seconds))
    reached = elapsed_seconds // per
    out = []
    for index, rung in enumerate(rail.RUNGS):
        out.append(
            {
                "id": rung["id"],
                "demo_due": index <= reached,
                "demo_at": _mmss(index * per),
                "real_date": rail.rung_due_on(rung, case, case_mod.deadlines(case)),
                "citation": rung["citation"],
            }
        )
    return {
        "seconds_per_rung": per,
        "elapsed": elapsed_seconds,
        "reached": reached,
        "rungs": out,
        "label": f"demo clock, {_word(per // 60)} minute per rung; real cases run on the dates beside it",
    }


def runtime_state():
    """(state, sprite name, note). One answer for every endpoint that reports what is serving."""
    name = os.environ.get("SPRITE_NAME") or ""
    if name:
        return "running", name, "Served from Sprite %s. The case state is still the folder." % name
    if os.environ.get("SPRITE_ENV_SOCKET") or os.environ.get("FLY_COMPUTE_ID"):
        return "running", "", "Served from a Sprite. The case state is still the folder."
    return "not_created", "", "Nothing on this page needs a running agent. The state is the folder."


def evidence_api(case, store):
    """Counts and statuses, not paths. Enough to prove the work, nothing to leak."""
    filed = [d for d in case.get("documents", [])]
    state, _sprite, note = runtime_state()
    return {
        "case_id": case["case_id"],
        "rail": case["rail"],
        "status": case["status"],
        "label": case["label"],
        "sprite_state": state,
        "sprite_state_note": note,
        "folder": {
            "backend": store.kind,
            "files": len(store.list_folder(case["case_id"])),
            "documents_filed": len(filed),
            "evidence_items": len(case["evidence"]),
        },
        "gate": {
            "letters_built": len(case.get("rungs", [])),
            "letters_accepted": sum(1 for r in case.get("rungs", []) if r.get("status") == "filed"),
            "refusals": sum(1 for entry in case.get("log", []) if entry.get("event") == "rung.blocked"),
            "refusal_events": [entry for entry in case.get("log", []) if entry.get("event") == "rung.blocked"],
        },
        "model": case.get("model", {}),
        "clock": {
            "mode": case.get("clock", {}).get("mode"),
            "demo_seconds_per_rung": case.get("clock", {}).get("demo_seconds_per_rung"),
            "next_action_at": case.get("next_action_at"),
        },
        "log_tail": case.get("log", [])[-5:],
    }
