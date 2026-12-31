"""The case page, server-rendered. No framework, no build step.

The page shows the ladder with both clocks side by side: the date the regulation
gives the rung, and the demo offset the accelerated clock uses. A judge can read
which one is which without being told.
"""
from html import escape

from . import engine, rail
from .core import long_date


def _e(value):
    return escape(str(value if value is not None else ""))


def _status_class(status):
    return {"filed": "filed", "due": "due", "blocked": "blocked"}.get(status, "upcoming")


def _rung_block(case, rung, letter, demo, prefill=None):
    verdict = letter["verdict"]
    status = "blocked" if not verdict["accepted"] else "filed"
    rows = []
    for sentence in verdict["sentences"]:
        classes = ["line"]
        mark = ""
        if sentence["status"] == "refused":
            classes.append("struck")
        if sentence["kind"] == "quote":
            mark = f'<span class="src">{_e(sentence.get("evidence_id"))}</span>'
        elif sentence["kind"] == "computed":
            mark = '<span class="src">computed</span>'
        rows.append(f'<div class="{" ".join(classes)}">{_e(sentence["text"])}{mark}</div>')

    needs = ""
    if verdict["needs"]:
        items = []
        for need in verdict["needs"]:
            form = (
                '<form method="post" action="/case/%s/evidence" class="inline-form">'
                '<input type="hidden" name="slot" value="%s">'
                '<input type="hidden" name="label" value="%s">'
                '<textarea name="text" rows="2" placeholder="%s">%s</textarea>'
                '<button class="btn" type="submit">Add this and re-run the gate</button>'
                "</form>"
            ) % (_e(case["case_id"]), _e(need["slot"]), _e(need["label"]), _e(need["want"]),
                 _e((prefill or {}).get(need["slot"], "")))
            why = ('<br><span class="n-want">%s</span>' % _e(need["why"])) if need.get("why") else ""
            items.append('<li><b>%s</b>: %s%s%s</li>' % (_e(need["label"]), _e(need["want"]), why, form))
        needs = '<div class="needs"><div class="n-label">what this rung needs</div><ul>' + "".join(items) + "</ul></div>"

    codes = ", ".join(verdict["codes"]) if verdict["codes"] else "every sentence sourced"
    return f"""
    <section class="rung-block">
      <div class="rung-head">
        <div>
          <h3>{_e(rung['name'])}</h3>
          <div class="cite {'legal' if rung['kind'] == 'legal' else ''}">{_e(rung['citation'])}</div>
        </div>
        <div class="rung-when">
          <div class="real">{_e(long_date(demo['real_date']))}</div>
          <div class="demo">demo {_e(demo['demo_at'])}</div>
          <span class="pill {_status_class(status)}">{status}</span>
        </div>
      </div>
      <div class="letter compact">{''.join(rows)}
        <div class="lfoot"><span>{verdict['stats']['sentences']} sentences · {verdict['stats']['quotes']} quote · {verdict['stats']['computed']} computed</span><span>{_e(codes)}</span></div>
      </div>
      {needs}
      <form method="post" action="/case/{_e(case['case_id'])}/run" class="inline-form">
        <input type="hidden" name="rung" value="{_e(rung['id'])}">
        <button class="btn" type="submit">Run this rung now</button>
        <span class="beat-status">the daily automation calls the same entry point</span>
      </form>
    </section>"""


def case_page(case, store, message=None, prefill=None):
    ladder = engine.ladder_view(case)
    demo = engine.demo_clock_state(case, 0)
    demo_by_id = {d["id"]: d for d in demo["rungs"]}
    blocks = []
    for rung in rail.RUNGS:
        letter = engine.evaluate(case, rung["id"])
        blocks.append(_rung_block(case, rung, letter, demo_by_id[rung["id"]], prefill))

    dl = case.get("deadlines") or {}
    evidence = "".join(
        f'<li><span class="ev-id">{_e(item["id"])}</span> <b>{_e(item["label"])}</b>'
        f'<div class="ev-text">{_e(item["text"][:240])}</div></li>'
        for item in case["evidence"]
    )
    unverified = "".join(
        f'<li><b>{_e(item["label"])}</b> {_e(item["why"])}</li>' for item in case.get("unverified", [])
    )
    folder = "".join(
        f'<li><span>{_e(item["name"])}</span><span class="dim">{item["files"] if item.get("dir") else str(item["bytes"]) + " B"}</span></li>'
        for item in store.list_folder(case["case_id"])
    )
    banner = f'<div class="banner">{_e(message)}</div>' if message else ""
    if getattr(store, "needs_reconnect", False):
        banner = (
            '<div class="banner" style="border-color:rgba(255,95,82,.45);background:rgba(255,95,82,.07);color:var(--red)">'
            "Reconnect Box. The grant lapsed, so the agent cannot file or read right now. The case in the folder is untouched.</div>"
        ) + banner

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(case['case_id'])} · Kaseka</title>
<link rel="stylesheet" href="/site/styles.css">
<style>
  body {{ background: #07080a; }}
  .case-head {{ padding: 40px 0 10px; }}
  .case-head h1 {{ font-size: clamp(1.6rem, 3vw, 2.4rem); }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(148px, 1fr)); gap: 10px; margin: 22px 0 8px; }}
  .meta-grid div {{ border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; background: var(--panel); }}
  .meta-grid .k {{ font-family: var(--mono); font-size: 10.5px; letter-spacing: .1em; text-transform: uppercase; color: var(--mute); }}
  .meta-grid .v {{ font-family: var(--mono); font-size: 13px; margin-top: 4px; }}
  .rung-block {{ border-top: 1px solid var(--line); padding: 22px 0; }}
  .rung-head {{ display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; margin-bottom: 12px; }}
  .rung-head h3 {{ margin: 0 0 4px; font-size: 1.05rem; }}
  .rung-when {{ text-align: right; font-family: var(--mono); font-size: 11.5px; }}
  .rung-when .real {{ color: var(--text); }}
  .rung-when .demo {{ color: var(--mute); margin: 2px 0 6px; }}
  .letter.compact {{ font-size: 12px; padding: 18px 20px; min-height: 0; }}
  .needs ul {{ margin: 8px 0 0; padding-left: 18px; font-size: 13px; color: #c9ccd3; }}
  .needs textarea {{ width: 100%; margin-top: 8px; background: #080a0d; color: var(--text); border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font-family: var(--mono); font-size: 12px; }}
  .inline-form {{ display: flex; align-items: center; gap: 12px; margin-top: 14px; flex-wrap: wrap; }}
  .banner {{ border: 1px solid rgba(79,214,160,.4); background: rgba(79,214,160,.08); color: var(--green); border-radius: 10px; padding: 10px 14px; font-size: 13px; margin: 14px 0; }}
  .cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 26px 0 60px; }}
  .cols ul {{ list-style: none; margin: 0; padding: 0; font-family: var(--mono); font-size: 12px; }}
  .cols li {{ padding: 6px 0; border-bottom: 1px dotted var(--line); display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }}
  .cols li .ev-text {{ flex-basis: 100%; color: var(--mute); font-size: 11.5px; }}
  .cols li .dim {{ color: var(--mute); }}
  .panel {{ border: 1px solid var(--line); border-radius: 12px; background: var(--panel); padding: 16px 18px; }}
  @media (max-width: 800px) {{ .cols {{ grid-template-columns: 1fr; }} }}
</style></head>
<body>
<div class="topbar"><div class="wrap topbar-inner"><div class="brand"><span class="mark">K</span> Kaseka</div>
<div class="topbar-meta">case page · {_e(case['label'])}</div></div></div>
<main><div class="wrap">
  <div class="case-head">
    <p class="eyebrow">{_e(rail.RAIL_NAME)}</p>
    <h1>{_e(case['case_id'])}</h1>
    <p class="lede">{_e(case['merchant']['name'])} refused a refund of ${_e(case['amount']['value'])}. The case file holds {len(case.get('documents', []))} documents and the ladder runs on its own clock.</p>
    {banner}
    <div class="meta-grid">
      <div><div class="k">notice window closes</div><div class="v">{_e(long_date(dl.get('window_closes')) if dl.get('window_closes') else '')}</div></div>
      <div><div class="k">acknowledgment due</div><div class="v">{_e(long_date(dl.get('ack_by')) if dl.get('ack_by') else '')}</div></div>
      <div><div class="k">resolution due</div><div class="v">{_e(long_date(dl.get('resolve_by')) if dl.get('resolve_by') else '')}</div></div>
      <div><div class="k">next action</div><div class="v">{_e(case.get('next_action_at') or 'none, case closed')}</div></div>
      <div><div class="k">status</div><div class="v">{_e(case['status'])}</div></div>
      <div><div class="k">model calls</div><div class="v">{case['model']['calls']} · ${_e(case['model']['cost_usd'])}</div></div>
    </div>
    <p class="rail-note">The demo clock runs one minute per rung and is labelled on every rung. The date beside it is the date the regulation gives. Real cases wait for the real date; nothing here pretends a week has passed.</p>
  </div>
  {''.join(blocks)}
  <div class="cols">
    <div class="panel"><h3>Evidence</h3><ul>{evidence}</ul>
      {f'<h3 style="margin-top:16px">Unverified</h3><ul>{unverified}</ul>' if unverified else ''}
    </div>
    <div class="panel"><h3>Case folder</h3><ul>{folder}</ul>
      <p class="note">Backend {_e(store.kind)}. One numbered document per rung, in order.</p>
      <p class="note"><a href="/api/evidence?case={_e(case['case_id'])}" style="color:var(--green)">/api/evidence</a> · <a href="/site/index.html" style="color:var(--green)">judge page</a></p>
    </div>
  </div>
</div></main>
</body></html>"""


NEW_CASE_DEFAULTS = {
    "consumer_name": "Sample Cardholder",
    "creditor_name": "Meridian Card Services",
    "billing_inquiry_address": "Billing Inquiries, PO Box 4412, Boise, ID 83701",
    "merchant_name": "Northgate Home Supply",
    "account_last4": "8842",
    "statement_line": "12/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00",
    "merchant_message": (
        "We have reviewed your request and cannot offer a refund because the item was "
        "delivered as described. This is our final position."
    ),
    "amount": "142.00",
    "statement_date": "2026-12-02",
    "merchant_message_date": "2026-12-19",
    "notice_sent": "2027-01-02",
    "instrument": "credit",
}


def _selected(option, chosen):
    return " selected" if option == (chosen or "") else ""


def new_case_page(message=None, store=None, prefill=None):
    banner = f'<div class="banner">{_e(message)}</div>' if message else ""
    if getattr(store, "needs_reconnect", False):
        banner = (
            '<div class="banner" style="border-color:rgba(255,95,82,.45);background:rgba(255,95,82,.07);color:var(--red)">'
            "Reconnect Box. The grant lapsed, so the agent cannot file or read right now. The case in the folder is untouched.</div>"
        ) + banner
    # A failed submit keeps every word the person typed; nothing is thrown away.
    value = dict(NEW_CASE_DEFAULTS)
    for key, typed in (prefill or {}).items():
        if key in value and isinstance(typed, str):
            value[key] = typed
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>New case · Kaseka</title><link rel="stylesheet" href="/site/styles.css">
<style>
  body {{ background: #07080a; }}
  form {{ max-width: 720px; margin: 30px 0 80px; display: grid; gap: 12px; }}
  label {{ font-family: var(--mono); font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--mute); }}
  input, textarea, select {{ width: 100%; background: #080a0d; color: var(--text); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; font-family: var(--mono); font-size: 12.5px; }}
  .row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
  .hint {{ font-size: 12px; color: var(--mute); }}
</style></head>
<body><div class="topbar"><div class="wrap topbar-inner"><div class="brand"><span class="mark">K</span> Kaseka</div>
<div class="topbar-meta">paste only · no upload</div></div></div>
<main><div class="wrap">
  <h1 style="font-size:2rem;margin:34px 0 6px">Open a case.</h1>
  <p class="lede">Paste the statement line and the merchant's reply. Everything the agent prints comes from one of those two places.</p>
  {banner}
  <form method="post" action="/new">
    <div class="row">
      <div><label for="consumer_name">Your name</label><input id="consumer_name" name="consumer_name" value="{_e(value['consumer_name'])}"></div>
      <div><label for="creditor_name">Card issuer</label><input id="creditor_name" name="creditor_name" value="{_e(value['creditor_name'])}"></div>
    </div>
    <div><label for="billing_inquiry_address">Billing inquiries address (printed on the statement)</label><input id="billing_inquiry_address" name="billing_inquiry_address" value="{_e(value['billing_inquiry_address'])}"></div>
    <div class="row">
      <div><label for="merchant_name">Merchant</label><input id="merchant_name" name="merchant_name" value="{_e(value['merchant_name'])}"></div>
      <div><label for="account_last4">Card last four</label><input id="account_last4" name="account_last4" value="{_e(value['account_last4'])}"></div>
    </div>
    <div><label for="statement_line">Statement line, pasted exactly</label><textarea id="statement_line" name="statement_line" rows="2">{_e(value['statement_line'])}</textarea></div>
    <div><label for="merchant_message">The merchant's reply, pasted exactly</label><textarea id="merchant_message" name="merchant_message" rows="3">{_e(value['merchant_message'])}</textarea></div>
    <div class="row">
      <div><label for="amount">Amount</label><input id="amount" name="amount" value="{_e(value['amount'])}"></div>
      <div><label for="statement_date">Statement date</label><input id="statement_date" name="statement_date" value="{_e(value['statement_date'])}"></div>
    </div>
    <div class="row">
      <div><label for="merchant_message_date">Merchant reply date</label><input id="merchant_message_date" name="merchant_message_date" value="{_e(value['merchant_message_date'])}"></div>
      <div><label for="notice_sent">Notice date</label><input id="notice_sent" name="notice_sent" value="{_e(value['notice_sent'])}"></div>
    </div>
    <div><label for="instrument">Card type</label>
      <select id="instrument" name="instrument"><option value="credit"{_selected('credit', value['instrument'])}>credit card (Regulation Z)</option><option value="debit"{_selected('debit', value['instrument'])}>debit or prepaid (Regulation E, refused)</option></select>
      <p class="hint">The debit option is here so you can watch the rail refuse a case it cannot carry.</p>
    </div>
    <div><button class="btn btn-primary" type="submit">Build the case file</button></div>
  </form>
</div></main></body></html>"""

def case_error_page(message, case_id=None):
    """The smallest honest page: what went wrong, and that no case state is shown because none could be read."""
    label = f"Case {_e(case_id)}" if case_id else "This case"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Not saved · Kaseka</title><link rel="stylesheet" href="/site/styles.css">
<style> body {{ background: #07080a; }} .panel {{ max-width: 720px; margin: 60px 0; }} </style>
</head><body><div class="topbar"><div class="wrap topbar-inner"><div class="brand"><span class="mark">K</span> Kaseka</div>
<div class="topbar-meta">nothing shown that was not saved</div></div></div>
<main><div class="wrap"><div class="panel">
  <h1 style="font-size:1.6rem;margin:0 0 10px">{label}</h1>
  <div class="banner">{_e(message)}</div>
  <p class="hint">The case folder could not be read, so this page shows none of its contents. Nothing here is a claim about what was saved.</p>
  <p><a class="btn" href="/new">Start a new case</a></p>
</div></div></main></body></html>"""
