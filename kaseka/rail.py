"""The one rail: a US card billing error under Regulation Z, 12 CFR 1026.13.

Every date in this file is read off the regulation, not invented. The citations
were checked against the eCFR text of 12 CFR 1026.13 on 31 December 2026
(https://www.ecfr.gov/api/renderer/v1/content/enhanced/current/title-12?part=1026&section=1026.13).

Two things the regulation says that the first design got slightly wrong, and
which this file encodes correctly:

  (c)(2) The resolution deadline is "within 2 complete billing cycles (but in no
  event later than 90 days)". Two billing cycles is the deadline and 90 days is
  the outer cap, so the deadline is the earlier of the two, not day 90.

  (d)(2) is the rule that bars an adverse credit report while the dispute is
  open. (g) governs what the creditor may do after it has resolved the case.
"""
from datetime import date

from .core import plural, add_days, iso, long_date, money, parse_iso

RAIL_ID = "reg-z-billing-error"
RAIL_NAME = "US card billing error, Regulation Z"
RAIL_SOURCE = "12 CFR 1026.13"

# The billing error definitions this rail can carry. A refund that was issued and
# never credited is (a)(4); goods not accepted or not delivered as agreed is (a)(3).
ERROR_TYPES = {
    "credit_not_applied": {
        "label": "A refund or credit the merchant issued was never credited to the account",
        "citation": "12 CFR 1026.13(a)(4)",
        "text": "A reflection on a periodic statement of the creditor's failure to credit properly a payment or other credit issued to the consumer's account.",
    },
    "not_delivered": {
        "label": "The goods were not delivered as agreed",
        "citation": "12 CFR 1026.13(a)(3)",
        "text": "A reflection on or with a periodic statement of an extension of credit for property or services not accepted by the consumer or the consumer's designee, or not delivered to the consumer or the consumer's designee as agreed.",
    },
}

# Numbers a rung may print inside its own template text. Each is a figure the
# cited paragraphs themselves use, so a template cannot smuggle in a statistic.
LEGAL_FIGURES = ["60", "30", "2", "90"]

SENTENCE_TEMPLATES = {
    # 01 notice
    "01.sender": "{{consumer_name}}",
    "01.sender_address": "{{consumer_address}}",
    "01.creditor_block": "{{creditor_name}}",
    "01.creditor_address": "{{billing_inquiry_address}}",
    "01.salutation": "Dear {{creditor_name}},",
    "01.purpose": "I am writing to dispute a billing error on the account ending {{account_last4}}.",
    "01.basis": "This letter is a billing error notice under 12 CFR 1026.13(b).",
    "01.statement": "The charge appears on the statement dated {{statement_date}}.",
    "01.amount": "The amount in dispute is {{amount}}.",
    "01.merchant": "{{merchant_name}}'s reply, quoted exactly, was:",
    "01.assertion": "The dates and the account details in this letter are what I state from my own records; the enclosures are what I can show.",
    "01.request": "I request that you credit {{amount}} to the account and send the written explanation described in 12 CFR 1026.13(f)(1).",
    "01.ack": "Please send written acknowledgment within 30 days, as 12 CFR 1026.13(c)(1) requires.",
    "01.hold": "Under 12 CFR 1026.13(d) the disputed amount may not be collected and may not be reported as delinquent while this dispute is open.",
    "01.close": "Sincerely,",
    "01.signature": "{{consumer_name}}",
    "01.enclosures": "Enclosed: the statement line dated {{statement_date}}, and the merchant's reply dated {{merchant_message_date}}.",
    # 02 follow-up (product schedule)
    "02.salutation": "Dear {{creditor_name}},",
    "02.reference": "I am following up on my billing error notice dated {{notice_sent}}.",
    "02.ask": "Please confirm in writing that the notice was received and that an investigation is open.",
    "02.amount": "The amount in dispute is {{amount}}.",
    "02.close": "Sincerely,",
    "02.signature": "{{consumer_name}}",
    # 03 acknowledgment check record
    "03.title": "Acknowledgment check, 30 days after the notice.",
    "03.rule": "12 CFR 1026.13(c)(1) requires a written acknowledgment within 30 days of receiving a billing error notice.",
    "03.notice": "The notice was sent on {{notice_sent}}.",
    "03.status": "What has arrived in writing from the creditor, as I record it: {{ack_status}}.",
    "03.effect": "Where nothing has arrived, the record below is the finding that opens the escalation rung.",
    # 04 escalation
    "04.intro": "I am filing a complaint about a billing error that {{creditor_name}} has not resolved.",
    "04.facts": "The notice was sent on {{notice_sent}}. The amount in dispute is {{amount}}.",
    "04.ack": "What arrived in writing from the creditor, as I record it: {{ack_status}}.",
    "04.ask": "I am asking for the credit of {{amount}} and for the written explanation described in 12 CFR 1026.13(f)(1).",
    "04.regulator": "If the account is not corrected, I will file a complaint with the Consumer Financial Protection Bureau at consumerfinance.gov/complaint, and send this letter with it.",
    "04.close": "Sincerely,",
    "04.signature": "{{consumer_name}}",
    # close
    "05.head": "Case closed on {{close_date}}.",
    "05.outcome": "Outcome, as I recorded it: {{close_outcome}}.",
    "05.rail": "Filed under 12 CFR 1026.13.",
    "05.keep": "Keep this folder. It is the record of what was filed, and when.",
    "05.signature": "{{consumer_name}}",
}

# Computed sentences. Each one is a full sentence whose only variable is a date the
# engine computes from case state; the gate recomputes it and compares the text.
COMPUTED = {
    "notice_date_line": {
        "template": "{{date}}",
        "citation": "the date this notice is sent",
        "deadline": "notice_date",
    },
    "window_close": {
        "template": "The 60-day window for this notice closes on {{date}}.",
        "citation": "12 CFR 1026.13(b)(1)",
        "deadline": "window_closes",
    },
    "ack_due": {
        "template": "A written acknowledgment is due by {{date}}, 30 days after the notice.",
        "citation": "12 CFR 1026.13(c)(1)",
        "deadline": "ack_by",
    },
    "resolve_due": {
        "template": "The creditor must resolve the dispute by {{date}}, two complete billing cycles after the notice.",
        "citation": "12 CFR 1026.13(c)(2)",
        "deadline": "resolve_by",
    },
    "days_to_notice": {
        "template": "The notice was sent {{date}} {{count_word}} after the statement.",
        "count_word": "day",
        "citation": "12 CFR 1026.13(b)(1)",
        "deadline": "days_to_notice",
        "raw": True,
    },
}

# The slots a letter can use. `want` is what the refusal panel asks the user for
# when the slot has no evidence behind it.
SLOTS = {
    "consumer_address": {"label": "your address as it appears on the statement", "want": "the address the card is billed to", "source": "typed"},
    "consumer_name": {"label": "your name", "want": "the name you sign with", "source": "typed"},
    "creditor_name": {"label": "the creditor", "want": "the card issuer named on your statement", "source": "typed"},
    "merchant_name": {"label": "the merchant", "want": "the merchant's name as it appears on the statement line", "source": "typed"},
    "account_last4": {"label": "the account's last four digits", "want": "the last four digits of the card", "source": "typed"},
    "billing_inquiry_address": {
        "label": "the billing inquiries address",
        "want": "the billing inquiries address printed on your statement",
        "source": "typed",
        "why": "12 CFR 1026.13(b)(1) only starts the clock if the notice reaches the address disclosed on the statement.",
    },
    "statement_date": {"label": "the statement date", "want": "the date of the statement that shows the charge", "source": "typed", "render": "date"},
    "merchant_message_date": {"label": "the merchant's reply date", "want": "the date on the merchant's reply", "source": "typed", "render": "date"},
    "notice_sent": {"label": "the notice date", "want": "the date you sent the notice", "source": "typed", "render": "date"},
    "ack_status": {"label": "what the creditor sent", "want": "whether anything arrived in writing, and on what date", "source": "typed"},
    "amount": {
        "label": "the amount",
        "want": "the statement line showing the charge",
        "source": "evidence",
        "render": "currency",
        "why": "A figure in a letter is a claim about your statement. It has to come off the statement line itself.",
    },
    "merchant_refusal": {
        "label": "the merchant's refusal",
        "want": "the merchant's refusal, pasted exactly as they wrote it",
        "source": "evidence",
        "render": "verbatim",
    },
}

RUNGS = [
    {
        "id": "01-notice",
        "seq": 1,
        "name": "Billing error notice",
        "kind": "legal",
        "citation": "12 CFR 1026.13(b)(1)",
        "anchor": "notice_sent",
        "offset_days": 0,
        "document": "01-notice.txt",
        "requires": ["consumer_name", "consumer_address", "creditor_name", "billing_inquiry_address", "account_last4", "amount", "statement_date", "merchant_name", "merchant_message_date", "merchant_refusal"],
        "plan": [
            {"kind": "template", "template_id": "01.sender"},
            {"kind": "template", "template_id": "01.sender_address"},
            {"kind": "computed", "computed_id": "notice_date_line"},
            {"kind": "template", "template_id": "01.creditor_block"},
            {"kind": "template", "template_id": "01.creditor_address"},
            {"kind": "template", "template_id": "01.salutation"},
            {"kind": "template", "template_id": "01.purpose"},
            {"kind": "template", "template_id": "01.basis"},
            {"kind": "template", "template_id": "01.statement"},
            {"kind": "template", "template_id": "01.amount"},
            {"kind": "template", "template_id": "01.merchant"},
            {"kind": "quote", "slot": "merchant_refusal"},
            {"kind": "template", "template_id": "01.assertion"},
            {"kind": "computed", "computed_id": "window_close"},
            {"kind": "template", "template_id": "01.request"},
            {"kind": "template", "template_id": "01.ack"},
            {"kind": "computed", "computed_id": "ack_due"},
            {"kind": "template", "template_id": "01.hold"},
            {"kind": "template", "template_id": "01.close"},
            {"kind": "template", "template_id": "01.signature"},
            {"kind": "template", "template_id": "01.enclosures"},
        ],
    },
    {
        "id": "02-followup",
        "seq": 2,
        "name": "Follow-up",
        "kind": "product",
        "citation": "product schedule, no legal deadline",
        "anchor": "notice_sent",
        "offset_days": 7,
        "document": "02-followup.txt",
        "requires": ["consumer_name", "creditor_name", "notice_sent", "amount"],
        "plan": [
            {"kind": "template", "template_id": "02.salutation"},
            {"kind": "template", "template_id": "02.reference"},
            {"kind": "template", "template_id": "02.ask"},
            {"kind": "template", "template_id": "02.amount"},
            {"kind": "template", "template_id": "02.close"},
            {"kind": "template", "template_id": "02.signature"},
        ],
    },
    {
        "id": "03-acknowledgment-check",
        "seq": 3,
        "name": "Acknowledgment check",
        "kind": "legal",
        "citation": "12 CFR 1026.13(c)(1)",
        "anchor": "notice_sent",
        "offset_days": 30,
        "document": "03-acknowledgment-check.txt",
        "requires": ["notice_sent", "ack_status"],
        "plan": [
            {"kind": "template", "template_id": "03.title"},
            {"kind": "template", "template_id": "03.rule"},
            {"kind": "template", "template_id": "03.notice"},
            {"kind": "template", "template_id": "03.status"},
            {"kind": "computed", "computed_id": "ack_due"},
            {"kind": "template", "template_id": "03.effect"},
        ],
    },
    {
        "id": "04-escalation",
        "seq": 4,
        "name": "Escalation",
        "kind": "legal",
        "citation": "12 CFR 1026.13(c)(2)",
        "anchor": "resolve_by",
        "offset_days": 0,
        "document": "04-escalation.txt",
        "requires": ["consumer_name", "creditor_name", "notice_sent", "amount", "ack_status", "merchant_refusal"],
        "plan": [
            {"kind": "template", "template_id": "04.intro"},
            {"kind": "template", "template_id": "04.facts"},
            {"kind": "template", "template_id": "04.ack"},
            {"kind": "quote", "slot": "merchant_refusal"},
            {"kind": "template", "template_id": "01.assertion"},
            {"kind": "computed", "computed_id": "resolve_due"},
            {"kind": "template", "template_id": "04.ask"},
            {"kind": "template", "template_id": "04.regulator"},
            {"kind": "template", "template_id": "04.close"},
            {"kind": "template", "template_id": "04.signature"},
        ],
    },
]

CLOSE_RUNG = {
    "id": "05-close",
    "seq": 5,
    "name": "Close",
    "kind": "record",
    "citation": "12 CFR 1026.13(e), (f), (g)",
    "anchor": "notice_sent",
    "offset_days": 0,
    "document": "05-close.txt",
    "requires": ["consumer_name", "close_date", "close_outcome"],
    "plan": [
        {"kind": "template", "template_id": "05.head"},
        {"kind": "template", "template_id": "05.outcome"},
        {"kind": "computed", "computed_id": "days_to_notice"},
        {"kind": "template", "template_id": "05.rail"},
        {"kind": "template", "template_id": "05.keep"},
        {"kind": "template", "template_id": "05.signature"},
    ],
}

SLOTS.update(
    {
        "close_date": {"label": "the close date", "want": "the date the case closed", "source": "typed", "render": "date"},
        "close_outcome": {"label": "the outcome", "want": "one line: what the creditor did", "source": "typed"},
    }
)

RUNG_BY_ID = {r["id"]: r for r in RUNGS}
RUNG_BY_ID[CLOSE_RUNG["id"]] = CLOSE_RUNG


def default_billing_cycle_days():
    return 30


def compute_deadlines(case):
    """Every date in the ladder, from the regulation and the case's own dates.

    statement_date  the first statement that shows the error, typed by the user
    notice_date     the date the notice is sent, day 0 of the clock
    receipt_date    when the creditor received it, if the user has proof, else the send date
    """
    statement = parse_iso(case["statement"]["date"])
    notice = parse_iso(case["notice"]["sent_on"])
    receipt = parse_iso(case["notice"].get("received_on") or case["notice"]["sent_on"])
    cycle = int(case.get("billing_cycle_days") or default_billing_cycle_days())
    cycle = max(1, min(31, cycle))

    window_closes = add_days(statement, 60)          # 1026.13(b)(1)
    ack_by = add_days(receipt, 30)                   # 1026.13(c)(1)
    two_cycles = add_days(receipt, cycle * 2)
    cap = add_days(receipt, 90)                      # 1026.13(c)(2) outer bound
    resolve_by = two_cycles if two_cycles <= cap else cap
    return {
        "notice_date": iso(notice),
        "window_closes": iso(window_closes),
        "ack_by": iso(ack_by),
        "resolve_by": iso(resolve_by),
        "resolve_cap": iso(cap),
        "two_cycles": iso(two_cycles),
        "billing_cycle_days": cycle,
        "days_to_notice": (notice - statement).days,
    }


def render_computed(computed_id, deadlines):
    spec = COMPUTED[computed_id]
    value = deadlines[spec["deadline"]]
    rendered = str(value) if spec.get("raw") else long_date(value)
    template = spec["template"]
    if "{{count_word}}" in template:
        template = template.replace("{{count_word}}", plural(value, spec["count_word"]))
    return template.replace("{{date}}", rendered)


def rung_due_on(rung, case, deadlines):
    anchor = rung["anchor"]
    if anchor in deadlines:
        base = deadlines[anchor]
    else:
        base = case["notice"]["sent_on"]
    return iso(add_days(base, rung["offset_days"]))
