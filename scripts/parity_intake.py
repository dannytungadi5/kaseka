"""Prove the browser's own-case intake agrees with the engine.

site/intake.js rebuilds the notice letter from a visitor's two pastes. If it disagrees
with kaseka/rail.py or kaseka/intake.py by one date or one descriptor, a stranger gets a
verdict the engine would not give. This compares the parser, the date arithmetic, the
computed sentences and the assembled letter, sentence by sentence, against the engine.

Exit code is non-zero on any difference.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kaseka import case as case_mod, gate, intake, rail  # noqa: E402

LINES = [
    "09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00",
    "09/2 CORNER CAFE #12 PORTLAND OR 18.40",
    " 10/14  ACME TOOLS  #9911  SEATTLE WA  1,299.00 ",
    "12/31 SOME SHOP 9.99",
    "no date here 42.00",
]

# the sample's own typed facts, so the browser's rebuild has to equal the letter the
# engine filed for the sample: same sentences, same order, same dates
FIELDS = {
    "consumer_name": "Sample Cardholder",
    "consumer_address": "One Example Street, Boise, Idaho",
    "creditor_name": "Meridian Card Services",
    "merchant_name": "Northgate Home Supply",
    "account_last4": "8842",
    "billing_inquiry_address": "Billing Inquiries, PO Box 4412, Boise, ID 83701",
    "statement_date": "2026-09-02",
    "merchant_message_date": "2026-09-19",
}

DATES = [
    ("2026-09-02", "2026-09-21", 31),
    ("2026-12-31", "2027-01-04", 28),
    ("2026-02-27", "2026-03-01", 31),
]


def py_side():
    out = {"parse": [], "deadlines": [], "computed": [], "letter": None}
    for line in LINES:
        out["parse"].append(intake.parse_statement_line(line))
    for statement, notice, cycle in DATES:
        case = {
            "statement": {"date": statement},
            "notice": {"sent_on": notice, "received_on": notice},
            "billing_cycle_days": cycle,
        }
        out["deadlines"].append(rail.compute_deadlines(case))
    deadlines = out["deadlines"][0]
    out["computed"] = {cid: rail.render_computed(cid, deadlines) for cid in rail.COMPUTED}
    return out


def js_side():
    script = r"""
const fs = require('fs');
const path = require('path');
const root = process.argv[1];
global.KasekaGate = require(path.join(root, 'site', 'gate.js'));
require(path.join(root, 'site', 'intake.js'));
const K = globalThis.KasekaIntake;
const lines = JSON.parse(process.argv[2]);
const dates = JSON.parse(process.argv[3]);
const out = { parse: [], deadlines: [], computed: [], letter: null };
for (const line of lines) out.parse.push(K.parseStatementLine(line));
for (const d of dates) out.deadlines.push(K.deadlines(d[0], d[1], d[2]));
const data = JSON.parse(fs.readFileSync(path.join(root, 'site', 'data.js'), 'utf8').replace(/^[^=]*=/, '').replace(/;\s*$/, ''));
out.computed = {};
for (const cid of Object.keys(data.own_case.computed)) out.computed[cid] = K.renderComputed(data.own_case.computed[cid], out.deadlines[0]);
const fields = JSON.parse(process.argv[4]);
const built = K.build({
  statementLine: '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00',
  merchantMessage: 'We have reviewed your request and cannot offer a refund because the item was delivered as described. This is our final position.',
  statementDate: '2026-09-02',
  noticeDate: '2026-09-21',
  fields: fields
}, data);
out.letter = built.verdict.sentences.map((s) => s.text);
process.stdout.write(JSON.stringify(out));
"""
    done = subprocess.run(
        ["node", "-e", script, ROOT, json.dumps(LINES), json.dumps(DATES), json.dumps(FIELDS)],
        capture_output=True, text=True, cwd=ROOT,
    )
    if done.returncode:
        raise SystemExit("node failed:\n" + done.stdout + done.stderr)
    return json.loads(done.stdout)


def main():
    py, js = py_side(), js_side()
    failures = 0

    for i, line in enumerate(LINES):
        a, b = py["parse"][i], js["parse"][i]
        keys = ("amount", "mmdd", "descriptor")
        same = all((a.get(k) or None) == (b.get(k) or None) for k in keys)
        if not same:
            failures += 1
            print("parse differs  %-52s py=%s js=%s" % (line[:52], {k: a.get(k) for k in keys}, {k: b.get(k) for k in keys}))

    for i, (statement, notice, cycle) in enumerate(DATES):
        a, b = py["deadlines"][i], js["deadlines"][i]
        keys = ("notice_date", "window_closes", "ack_by", "resolve_by", "resolve_cap", "two_cycles", "billing_cycle_days")
        bad = [k for k in keys if str(a.get(k)) != str(b.get(k))]
        if bad:
            failures += 1
            print("deadlines differ %s %s: %s" % (statement, notice, ", ".join("%s py=%s js=%s" % (k, a.get(k), b.get(k)) for k in bad)))

    for cid, text in py["computed"].items():
        if js["computed"].get(cid) != text:
            failures += 1
            print("computed differs %-18s py=%r js=%r" % (cid, text, js["computed"].get(cid)))

    # the browser's own rebuild of the sample letter has to be the letter the engine files
    sample = json.load(open(os.path.join(ROOT, "fixtures", "sample-case.json")))
    engine_letter = [s.get("text") for s in (sample.get("letter", {}).get("after", {}).get("sentences") or [])]
    if engine_letter and js["letter"] != engine_letter:
        failures += 1
        for i, (a, b) in enumerate(zip(engine_letter, js["letter"])):
            if a != b:
                print("letter differs at %d\n  engine=%r\n  browser=%r" % (i, a, b))
                break
        if len(engine_letter) != len(js["letter"]):
            print("letter length engine=%d browser=%d" % (len(engine_letter), len(js["letter"])))

    print("intake parity: %d parser lines, %d date sets, %d computed sentences, letter %s; differences: %d" % (
        len(LINES), len(DATES), len(py["computed"]),
        "identical" if not failures else "differs", failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
