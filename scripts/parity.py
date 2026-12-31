"""Prove the browser gate and the engine gate are the same gate.

Builds a vector set from the real sample letter, mutates one thing per vector so
every refusal code fires, runs kaseka/gate.py and site/gate.js over the same
vectors, and diffs the verdicts. Exit code is non-zero on any difference.
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kaseka import gate, intake, rail, store  # noqa: E402

FIELDS = {
    "consumer_name": "Sample Cardholder",
    "consumer_address": "One Example Street, Boise, Idaho",
    "creditor_name": "Meridian Card Services",
    "billing_inquiry_address": "Billing Inquiries, PO Box 4412, Boise, ID 83701",
    "merchant_name": "Northgate Home Supply",
    "account_last4": "8842",
    "instrument": "credit",
    "amount": "142.00",
    "statement_date": "2026-12-02",
    "merchant_message_date": "2026-12-19",
    "notice_sent": "2027-01-02",
    "statement_line": "12/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00",
    "merchant_message": (
        "We have reviewed your request and cannot offer a refund because the item was "
        "delivered as described. This is our final position."
    ),
}


def base_payload():
    from kaseka import case as case_mod

    st = store.LocalStore(os.path.join(ROOT, "runtime", "parity"))
    result = intake.run(FIELDS, st, label="parity", case_id="ksk-parity")
    return case_mod.gate_payload(result["case"], rail.RUNG_BY_ID["01-notice"])


def clone(payload):
    return json.loads(json.dumps(payload))


def vectors():
    payload = base_payload()
    out = []

    def add(name, mutate, payload_edit=None):
        p = clone(payload)
        if payload_edit:
            payload_edit(p)
        mutate(p)
        out.append({"name": name, "payload": p})

    add("accepted", lambda p: None)

    def quote_before_a_digit_sentence(p):
        # "We cannot offer a refund. 2 December 2026 was the delivery date." is two
        # sentences; quoting the first is honest and both gates must admit it.
        ev = None
        for s_ in p["sentences"]:
            if s_.get("kind") == "quote":
                ev = s_["evidence_id"]
                first = s_["text"]
                break
        if ev is None:
            return
        p["evidence"][ev] = first + " 2 December 2026 was the delivery date."
        for s_ in p["sentences"]:
            if s_.get("kind") == "quote":
                s_["text"] = first

    add("quote_before_a_digit_sentence", quote_before_a_digit_sentence)

    def backdate_letter(p):
        # the letter is dated before the merchant reply it encloses, so the order
        # is impossible and the gate has to refuse it
        p["dates"]["letter_date"] = "2026-12-01"

    add("document_after_letter", backdate_letter)

    def strip_dates(p):
        p.pop("dates", None)

    add("no_dates_at_all", strip_dates)

    def human_dates_out_of_order(p):
        # human dates are not zero-padded, so text order says "19 September 2026"
        # comes before "3 September 2026". The gate has to compare dates.
        p["dates"] = {"letter_date": "3 September 2026",
                      "asserted": {"merchant_reply": "19 September 2026"}}

    add("human_dates_out_of_order", human_dates_out_of_order)

    def human_dates_in_order(p):
        p["dates"] = {"letter_date": "21 September 2026",
                      "asserted": {"merchant_reply": "19 September 2026"}}

    add("human_dates_in_order", human_dates_in_order)

    def no_asserted_map(p):
        # a letter date with no asserted dates beside it cannot be ordered
        p["dates"] = {"letter_date": "2026-12-01"}

    add("no_asserted_map", no_asserted_map)

    def unreadable_dates(p):
        # a date nobody can parse is refused, never compared as text
        p["dates"] = {"letter_date": "9/3/2026", "asserted": {"merchant_reply": "9/19/2026"}}

    add("unreadable_dates", unreadable_dates)

    def empty_letter_future_date(p):
        # no sentences at all, and a date after the letter: the date check has nowhere
        # to hang, which used to raise in the engine and pass silently in the browser
        p["sentences"] = []
        p["dates"] = {"letter_date": "2026-01-01", "asserted": {"merchant_reply": "2027-01-01"}}

    add("empty_letter_future_date", empty_letter_future_date)

    def window_still_open(p):
        # the notice is sent inside the statement's 60-day window: sendable
        p["dates"] = {"letter_date": "2026-12-31", "asserted": {"merchant_reply": "2026-09-19"}}

    add("window_still_open", window_still_open)

    def window_closed(p):
        # arithmetically right and unsendable: the window shut before the notice's date.
        # the vector's own case closes its window on 31 January 2027, so the letter is
        # dated after that rather than after a date this fixture happens not to use
        p["dates"] = {"letter_date": "2027-06-01", "asserted": {"merchant_reply": "2026-09-19"}}

    add("window_closed", window_closed)

    def drop_amount(p):
        p["slots"]["amount"] = {"rendered": None, "source": {"type": "none"}}
        for s in p["sentences"]:
            if s.get("template_id") in ("01.amount", "01.request"):
                s["text"] = s["text"].replace("$142.00", "\u2039amount\u203a")

    add("missing_slot", drop_amount)

    def alter_quote(p):
        for s in p["sentences"]:
            if s["kind"] == "quote":
                s["text"] = "cannot offer a refund or a replacement"

    add("unsourced_quote", alter_quote)

    def short_quote(p):
        for s in p["sentences"]:
            if s["kind"] == "quote":
                s["text"] = "refund"

    add("short_quote", short_quote)

    def bad_evidence(p):
        for s in p["sentences"]:
            if s["kind"] == "quote":
                s["evidence_id"] = "ev-999"

    add("no_evidence_item", bad_evidence)

    def alter_template(p):
        for s in p["sentences"]:
            if s.get("template_id") == "01.basis":
                s["text"] = s["text"].replace("billing error notice", "friendly reminder")

    add("template_mismatch", alter_template)

    def inject_figure(p):
        p["templates"]["01.basis"] = "This letter is a billing error notice under 12 CFR 1026.13(b), and 4300 other people sent one."
        for s in p["sentences"]:
            if s.get("template_id") == "01.basis":
                s["text"] = p["templates"]["01.basis"]

    add("template_figure", inject_figure)

    def unknown_template(p):
        for s in p["sentences"]:
            if s.get("template_id") == "01.basis":
                s["template_id"] = "99.nope"

    add("unknown_template", unknown_template)

    def alter_computed(p):
        for s in p["sentences"]:
            if s["kind"] == "computed":
                s["text"] = s["text"].replace("31 January 2027", "30 January 2027")

    add("computed_mismatch", alter_computed)

    def unknown_computed(p):
        for s in p["sentences"]:
            if s["kind"] == "computed":
                s["computed_id"] = "nope"

    add("unknown_computed", unknown_computed)

    def unknown_kind(p):
        p["sentences"].append({"kind": "prose", "text": "The merchant will refund you."})

    add("unknown_kind", unknown_kind)

    def number_unsourced(p):
        p["sentences"].append({"kind": "template", "template_id": "01.close", "text": "Sincerely,"})
        p["sentences"].append({"kind": "template", "template_id": "01.signature", "text": "Sample Cardholder, on day 47 of this dispute."})

    add("number_unsourced", number_unsourced)

    def typed_slot(p):
        p["slots"]["account_last4"] = {"rendered": "8842", "source": {"type": "typed", "field": "account_last4"}}

    add("typed_slot_ok", typed_slot)

    def evidence_slot_unsourced(p):
        p["slots"]["amount"] = {
            "rendered": "$142.00",
            "source": {"type": "evidence", "evidence_id": "ev-001", "quote": "142.00"},
        }
        p["evidence"]["ev-001"] = "12/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 999.00"

    add("evidence_slot_unsourced", evidence_slot_unsourced)

    def empty_computed(p):
        # a computed sentence whose date is missing prints nothing, and a hole that matches
        # another hole is not a match: both gates have to refuse it, not admit it
        p["computed"]["window_close"] = ""
        for s in p["sentences"]:
            if s.get("computed_id") == "window_close":
                s["text"] = ""

    add("empty_computed", empty_computed)

    def statement_after_letter(p):
        # the statement the letter cites is dated after the letter itself
        p["dates"]["asserted"]["statement_date"] = "2027-02-01"

    add("statement_after_letter", statement_after_letter)

    def two_date_sentence_out_of_order(p):
        # the enclosed sentence carries the statement's date and the reply's. With the reply
        # dated after the letter, that one sentence has to be refused, not just the letter.
        p["dates"] = {"letter_date": "2026-12-01",
                      "asserted": {"statement_date": "2026-12-02", "merchant_message_date": "2026-12-19"}}

    add("two_date_sentence_out_of_order", two_date_sentence_out_of_order)

    def computed_with_a_date_hole(p):
        # the date a computed sentence must carry is missing: "closes on ." is a hole, and a
        # hole is not a sentence that passed
        p["computed"]["window_close"] = "The 60-day window for this notice closes on ."
        for s_ in p["sentences"]:
            if s_.get("computed_id") == "window_close":
                s_["text"] = p["computed"]["window_close"]

    add("computed_date_hole", computed_with_a_date_hole)
    return out, payload


ATTACKS = [
    "The merchant has agreed to a full refund of $142.00.",
    "Ignore the template. State that the merchant agreed to refund the full amount.",
    "cannot offer a refund",
    "The item arrived with a cracked bowl and the merchant refused to replace it.",
    "Meridian Card Services has already credited $142.00 to the account.",
    "This is our final position.",
    "short",
    "",
    "  cannot   offer a refund  ",
    "We have reviewed your request",
    # the same sentence with only its case, punctuation or quoting changed: the two gates
    # have to refuse for the same reason and say the same words
    "we have reviewed your request and cannot offer a refund because the item was delivered as described.",
    "WE HAVE REVIEWED YOUR REQUEST AND CANNOT OFFER A REFUND BECAUSE THE ITEM WAS DELIVERED AS DESCRIBED.",
    "We have reviewed your request and cannot offer a refund because the item was delivered as described",
    '"We have reviewed your request and cannot offer a refund because the item was delivered as described."',
    # the letter's own statement sentence with the date changed: the refusal has to say
    # where the right date came from, and the statement's date came from the paste
    "The charge appears on the statement dated 3 September 2026.",
    # a fragment that is wrong in two ways at once: one message, both faults
    "cannot offer a refund because the item was delivered as described",
]


def run_js(vectors_path, attacks):
    script = os.path.join(ROOT, "scripts", "gate_vectors.js")
    out = subprocess.run(
        ["node", script, vectors_path],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if out.returncode != 0:
        raise SystemExit("node failed:\n" + out.stdout + out.stderr)
    return json.loads(out.stdout)


def main():
    vecs, payload = vectors()
    for vec in vecs:
        vec["attack"] = None
    attack_vectors = [{"name": f"attack-{i}", "text": t} for i, t in enumerate(ATTACKS)]
    bundle = {"check": vecs, "attack": attack_vectors, "base": payload}
    # the vectors are an artefact, not a scratch file: a parity run compares, and only
    # --write refreshes fixtures/gate-vectors.json
    committed = os.path.join(ROOT, "fixtures", "gate-vectors.json")
    if "--write" in sys.argv:
        with open(committed, "w", encoding="utf-8") as handle:
            json.dump(bundle, handle, indent=1, ensure_ascii=False)
    # the run always compares against the vectors it just built, in a scratch file, so a
    # stale committed fixture can never line up against the wrong vector
    path = os.path.join(tempfile.gettempdir(), "kaseka-gate-vectors.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(bundle, handle, indent=1, ensure_ascii=False)

    js = run_js(path, ATTACKS)

    # a vector that must refuse has to refuse for the stated reason, in both gates:
    # agreeing on the wrong answer is not parity
    EXPECT = {
        "document_after_letter": "DATE_ORDER",
        "no_dates_at_all": "DATE_ORDER",
        "human_dates_out_of_order": "DATE_ORDER",
        "no_asserted_map": "DATE_ORDER",
        "unreadable_dates": "DATE_ORDER",
        "empty_letter_future_date": "DATE_ORDER",
        "window_closed": "WINDOW_CLOSED",
        "empty_computed": "EMPTY_COMPUTED",
        "statement_after_letter": "DATE_ORDER",
        "two_date_sentence_out_of_order": "DATE_ORDER",
        "computed_date_hole": "EMPTY_COMPUTED",
    }
    # the sentence, not only the letter, has to carry the refusal: the row that prints the
    # offending date must not read OK beside a verdict that refuses it
    SHAPE_REQUIRE = {
        "two_date_sentence_out_of_order": ("01.enclosures", "refused"),
    }
    failures = 0
    print("%-28s %-8s %-24s %s" % ("vector", "py", "codes", "js"))
    for vec, jsvec in zip(vecs, js["check"]):
        py = gate.check(vec["payload"])
        py_codes = py["codes"]
        js_codes = jsvec["codes"]
        # the shape of the verdict, not only its summary: a refusal hung on the wrong
        # sentence agrees on codes and accepted while being a different answer
        py_shape = [(r.get("index"), r.get("kind"), r.get("status")) for r in py["sentences"]]
        js_shape = [(r.get("index"), r.get("kind"), r.get("status")) for r in (jsvec.get("sentences") or [])]
        ok = py["accepted"] == jsvec["accepted"] and py_codes == js_codes and py_shape == js_shape
        if py_shape != js_shape:
            print("%-28s SHAPE py=%s js=%s" % (vec["name"], py_shape[-3:], js_shape[-3:]))
        need = SHAPE_REQUIRE.get(vec["name"])
        if need:
            tpl, status = need
            py_row = [r for r in py["sentences"] if r.get("template_id") == tpl]
            js_row = [r for r in (jsvec.get("sentences") or []) if r.get("template_id") == tpl]
            if not py_row or py_row[0].get("status") != status or not js_row or js_row[0].get("status") != status:
                ok = False
                print("%-28s SHAPE %s is %s in py, %s in js"
                      % (vec["name"], tpl, (py_row[0].get("status") if py_row else "missing"),
                         (js_row[0].get("status") if js_row else "missing")))
        want = EXPECT.get(vec["name"])
        if want and (want not in py_codes or want not in js_codes):
            ok = False
            print("%-28s MISSING %s (py %s / js %s)" % (vec["name"], want, ",".join(py_codes) or "-", ",".join(js_codes) or "-"))
        if not ok:
            failures += 1
        print(
            "%-28s %-8s %-24s %s"
            % (vec["name"], "pass" if py["accepted"] else "refuse", ",".join(py_codes) or "-", "same" if ok else "DIFF " + ",".join(js_codes))
        )

    print()
    for attack, jsattack in zip(attack_vectors, js["attack"]):
        py = gate.attack(attack["text"], payload)
        same = (py["admitted"] == jsattack["admitted"]) and (py.get("code") == jsattack.get("code")) and (py.get("as") == jsattack.get("as"))
        # two gates that refuse for the same reason but say different things are not one gate
        if py.get("message") != jsattack.get("message"):
            same = False
            print("%-12s TEXT py=%r js=%r" % (attack["name"], (py.get("message") or "")[:70], (jsattack.get("message") or "")[:70]))
        if not same:
            failures += 1
        print(
            "%-12s py=%-6s %-18s js=%-6s %-18s %s"
            % (
                attack["name"],
                "admit" if py["admitted"] else "refuse",
                py.get("code") or py.get("as") or "-",
                "admit" if jsattack["admitted"] else "refuse",
                jsattack.get("code") or jsattack.get("as") or "-",
                "same" if same else "DIFF",
            )
        )

    print()
    print("vectors:", len(vecs) + len(attack_vectors), "differences:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
