"""The case page, server-rendered. No framework, no build step.

The page shows the ladder with both clocks side by side: the date the regulation
gives the rung, and the demo offset the accelerated clock uses. A judge can read
which one is which without being told.

The two working pages are drawn in the same light language as site/styles.css:
paper background, ink text, cobalt for what is sourced, red for what is refused.
Nothing here invents a palette or a class the stylesheet does not have; the few
component rules the pages need are inlined below and built from the same
variables.
"""
from html import escape

from . import engine, rail
from .core import long_date


def _e(value):
    return escape(str(value if value is not None else ""))


def _status_class(status):
    return {"filed": "filed", "due": "due", "blocked": "blocked"}.get(status, "upcoming")


STYLE = """
  :root{
    --paper:#ffffff; --tint:#F4F4F0; --ink:#0B0B0E; --cobalt:#1B31E8; --red:#D8261C;
    --mute:#6B6E78; --line:#DDDED6; --soft:#2A2B31;
    --sans:'Instrument Sans',system-ui,sans-serif; --mono:'JetBrains Mono',ui-monospace,monospace;
  }
  body{background:var(--paper);color:var(--ink)}
  .k-main{width:min(100% - 48px,1080px);margin:0 auto;padding:44px 0 96px}
  /* the bar and the page line up on the same column, at every width */
  .k-nav{width:min(100% - 48px,1080px);margin:0 auto}
  .k-eyebrow{display:flex;align-items:center;gap:9px;font-family:var(--mono);font-size:11px;
    letter-spacing:.15em;text-transform:uppercase;color:var(--cobalt);margin:0 0 16px}
  .k-eyebrow i{width:7px;height:7px;background:var(--red);display:block;flex:none}
  /* the id is 36 unbroken characters; the small end of the scale is set so the
     hex run lands on one line under the date prefix even at 360px, never as an
     orphaned last character on a third line */
  .k-h1{margin:0 0 12px;font-size:clamp(21px,4.6vw,40px);line-height:1.06;letter-spacing:-.03em;font-weight:600;
    overflow-wrap:anywhere;word-break:break-word;hyphens:none}
  .k-h1 .k-id{overflow-wrap:anywhere;word-break:break-word;hyphens:none}
  .k-lede{margin:0 0 18px;font-size:16.5px;line-height:1.55;color:var(--soft);max-width:64ch}
  .k-lede b{color:var(--ink);font-weight:600}
  .k-banner{border:1px solid var(--line);border-left:3px solid var(--cobalt);background:var(--tint);
    padding:12px 14px;margin:0 0 18px;font-size:13.5px;line-height:1.5;color:var(--ink)}
  .k-banner.bad{border-left-color:var(--red)}
  .k-banner.warn{border-left-color:var(--red);background:#fff}
  .k-meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 16px}
  .k-meta > div{border:1px solid var(--line);background:#fff;padding:11px 13px;border-radius:2px}
  .k-meta .k{font-family:var(--mono);font-size:9.5px;letter-spacing:.12em;text-transform:uppercase;color:var(--mute)}
  .k-meta .v{font-family:var(--mono);font-size:12.5px;margin-top:5px;color:var(--ink)}
  .k-note{font-family:var(--mono);font-size:10.5px;line-height:1.7;color:var(--mute);margin:0 0 30px;max-width:76ch}
  .k-rung{border-top:1px solid var(--line);padding:26px 0}
  .k-rung-head{display:flex;justify-content:space-between;gap:18px;align-items:flex-start;margin-bottom:14px;flex-wrap:wrap}
  .k-rung-head h3{margin:0 0 6px;font-size:17px;letter-spacing:-.015em;font-weight:600}
  .k-cite{font-family:var(--mono);font-size:10px;letter-spacing:.1em;text-transform:uppercase;color:var(--mute)}
  .k-cite.legal{color:var(--cobalt)}
  .k-when{text-align:right;font-family:var(--mono);font-size:11px;color:var(--soft);white-space:nowrap}
  .k-when .demo{color:var(--mute);margin:3px 0 8px}
  .pill{display:inline-block;font-family:var(--mono);font-size:9px;letter-spacing:.14em;text-transform:uppercase;
    padding:4px 8px;border-radius:2px;border:1px solid var(--line)}
  .pill.filed{background:var(--cobalt);color:#fff;border-color:var(--cobalt)}
  .pill.blocked{background:#fff;color:var(--red);border-color:var(--red)}
  .pill.due,.pill.upcoming{background:var(--tint);color:var(--soft)}
  .k-doc{background:var(--tint);border:1px solid var(--line);border-radius:2px;padding:16px 18px;
    font-family:var(--mono);font-size:12px;line-height:1.75;color:var(--ink)}
  .k-doc .line{display:block;padding:1px 0 1px 11px;border-left:2px solid var(--cobalt);margin:1px 0}
  .k-doc .line.struck{color:var(--red);border-left-color:var(--red);text-decoration:line-through}
  .k-doc .src{font-size:9px;letter-spacing:.1em;text-transform:uppercase;color:var(--mute);margin-left:9px}
  .k-doc .lfoot{display:flex;justify-content:space-between;gap:12px;margin-top:12px;padding-top:10px;
    border-top:1px dotted var(--line);font-size:10px;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
  .k-needs{border:1px solid var(--line);border-left:3px solid var(--red);background:#fff;padding:14px 16px;margin:14px 0 0}
  .k-needs .n-label{font-family:var(--mono);font-size:9.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--red);margin-bottom:9px}
  .k-needs ul{margin:0;padding-left:18px;font-size:13.5px;line-height:1.6;color:var(--soft)}
  .k-needs li{margin:0 0 8px}
  .k-needs b{color:var(--ink)}
  .k-needs .n-want{color:var(--mute);font-size:12.5px}
  .k-needs .n-why{display:block;color:var(--mute);font-size:12px;margin-top:2px}
  textarea,input,select{width:100%;font-family:var(--mono);font-size:12.5px;color:var(--ink);
    background:#fff;border:1px solid var(--line);border-radius:2px;padding:9px 11px}
  textarea:focus,input:focus,select:focus{outline:2px solid var(--cobalt);outline-offset:1px}
  .k-btn{display:inline-flex;align-items:center;gap:8px;background:var(--cobalt);color:#fff;border:1px solid var(--cobalt);
    font-family:var(--mono);font-size:10px;letter-spacing:.13em;text-transform:uppercase;padding:11px 15px;
    border-radius:2px;cursor:pointer;font-weight:500}
  .k-btn:hover{background:#1223b8;border-color:#1223b8}
  .k-btn.ghost{background:#fff;color:var(--ink);border-color:var(--ink)}
  .k-btn.ghost:hover{background:var(--tint)}
  .k-form{display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap;margin-top:11px}
  .k-form textarea{flex:1 1 340px}
  .k-beat{font-family:var(--mono);font-size:10px;letter-spacing:.05em;color:var(--mute);align-self:center}
  .k-cols{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:30px 0 0}
  .k-card{border:1px solid var(--line);background:#fff;padding:16px 18px;border-radius:2px}
  .k-card h3{margin:0 0 10px;font-size:13.5px;letter-spacing:-.01em;font-weight:600}
  .k-card h3 + ul{margin-top:0}
  .k-list{list-style:none;margin:0;padding:0;font-family:var(--mono);font-size:11.5px}
  .k-list li{padding:7px 0;border-bottom:1px dotted var(--line);display:flex;justify-content:space-between;
    gap:12px;flex-wrap:wrap;color:var(--ink)}
  .k-list li:last-child{border-bottom:0}
  .k-list .ev-id{color:var(--cobalt)}
  .k-list .ev-text{flex-basis:100%;color:var(--mute);font-size:11px;line-height:1.5}
  .k-list .dim{color:var(--mute)}
  .k-field{margin:0 0 15px}
  .k-field > label{display:block;font-family:var(--mono);font-size:9.5px;letter-spacing:.13em;
    text-transform:uppercase;color:var(--mute);margin-bottom:6px}
  .k-row{display:grid;grid-template-columns:1fr 1fr;gap:15px}
  .k-hint{font-size:12.5px;line-height:1.5;color:var(--mute);margin:7px 0 0}
  .k-formcard{border:1px solid var(--line);background:#fff;border-radius:2px;padding:24px 26px;max-width:760px;margin:8px 0 0}
  .k-actions{margin:22px 0 0;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
  a.k-link{color:var(--cobalt);border-bottom:1px solid var(--cobalt)}
  @media(max-width:820px){.k-cols,.k-row{grid-template-columns:1fr}
    .k-when{white-space:normal;text-align:left}
    .k-doc{font-size:11.5px;padding:14px 12px}
    .k-main{padding:32px 0 72px}}
"""


def _shell(title, tag, body):
    """One page frame: the site's own nav, then the page."""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<link rel="stylesheet" href="/site/fonts/fonts.css">
<link rel="stylesheet" href="/site/styles.css">
<style>{STYLE}</style>
</head><body>
<div class="nav"><div class="shell nav-inner k-nav">
  <a class="brand" href="/site/index.html">
    <span class="seal" style="color:#fff;font-family:var(--mono);font-size:15px;font-weight:600;line-height:1">K</span>
    <span class="wordmark">Kaseka</span>
    <span class="brand-tag">{_e(tag)}</span>
  </a>
  <div class="navlinks"><a href="/site/index.html">The case file</a><a href="/new">New case</a></div>
</div></div>
<main class="k-main">
{body}
</main>
</body></html>"""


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
        rows.append(f'<span class="{" ".join(classes)}">{_e(sentence["text"])}{mark}</span>')

    needs = ""
    if verdict["needs"]:
        items = []
        for need in verdict["needs"]:
            form = (
                '<form method="post" action="/case/%s/evidence" class="k-form">'
                '<input type="hidden" name="slot" value="%s">'
                '<input type="hidden" name="label" value="%s">'
                '<textarea name="text" rows="2" placeholder="%s">%s</textarea>'
                '<button class="k-btn" type="submit">Add this and re-run the gate</button>'
                "</form>"
            ) % (_e(case["case_id"]), _e(need["slot"]), _e(need["label"]), _e(need["want"]),
                 _e((prefill or {}).get(need["slot"], "")))
            why = ('<span class="n-why">%s</span>' % _e(need["why"])) if need.get("why") else ""
            items.append('<li><b>%s</b>: %s%s%s</li>' % (_e(need["label"]), _e(need["want"]), why, form))
        needs = '<div class="k-needs"><div class="n-label">what this rung needs</div><ul>' + "".join(items) + "</ul></div>"

    codes = ", ".join(verdict["codes"]) if verdict["codes"] else "every sentence sourced"
    return f"""
    <section class="k-rung">
      <div class="k-rung-head">
        <div>
          <h3>{_e(rung['name'])}</h3>
          <div class="k-cite {'legal' if rung['kind'] == 'legal' else ''}">{_e(rung['citation'])}</div>
        </div>
        <div class="k-when">
          <div class="real">{_e(long_date(demo['real_date']))}</div>
          <div class="demo">demo {_e(demo['demo_at'])}</div>
          <span class="pill {_status_class(status)}">{status}</span>
        </div>
      </div>
      <div class="k-doc">{''.join(rows)}
        <div class="lfoot"><span>{verdict['stats']['sentences']} sentences · {verdict['stats']['quotes']} quote · {verdict['stats']['computed']} computed</span><span>{_e(codes)}</span></div>
      </div>
      {needs}
      <form method="post" action="/case/{_e(case['case_id'])}/run" class="k-form">
        <input type="hidden" name="rung" value="{_e(rung['id'])}">
        <button class="k-btn ghost" type="submit">Run this rung now</button>
        <span class="k-beat">the daily automation calls the same entry point</span>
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
        f'<li><span><span class="ev-id">{_e(item["id"])}</span> <b>{_e(item["label"])}</b></span>'
        f'<span class="ev-text">{_e(item["text"][:240])}</span></li>'
        for item in case["evidence"]
    )
    unverified = "".join(
        f'<li><span><b>{_e(item["label"])}</b></span><span class="ev-text">{_e(item["why"])}</span></li>'
        for item in case.get("unverified", [])
    )
    folder = "".join(
        f'<li><span>{_e(item["name"])}</span><span class="dim">{item["files"] if item.get("dir") else str(item["bytes"]) + " B"}</span></li>'
        for item in store.list_folder(case["case_id"])
    )
    banner = f'<div class="k-banner">{_e(message)}</div>' if message else ""
    if getattr(store, "needs_reconnect", False):
        banner = (
            '<div class="k-banner warn">Reconnect Box. The grant lapsed, so the agent cannot file or read '
            "right now. The case in the folder is untouched.</div>"
        ) + banner

    body = f"""
  <p class="k-eyebrow"><i></i>{_e(rail.RAIL_NAME)}</p>
  <h1 class="k-h1"><span class="k-id">{_e(case['case_id'])}</span></h1>
  <p class="k-lede"><b>{_e(case['merchant']['name'])}</b> refused a refund of <b>${_e(case['amount']['value'])}</b>.
  The case file holds {len(case.get('documents', []))} documents and the ladder runs on its own clock.</p>
  {banner}
  <div class="k-meta">
    <div><div class="k">notice window closes</div><div class="v">{_e(long_date(dl.get('window_closes')) if dl.get('window_closes') else '')}</div></div>
    <div><div class="k">acknowledgment due</div><div class="v">{_e(long_date(dl.get('ack_by')) if dl.get('ack_by') else '')}</div></div>
    <div><div class="k">resolution due</div><div class="v">{_e(long_date(dl.get('resolve_by')) if dl.get('resolve_by') else '')}</div></div>
    <div><div class="k">next action</div><div class="v">{_e(case.get('next_action_at') or 'none, case closed')}</div></div>
    <div><div class="k">status</div><div class="v">{_e(case['status'])}</div></div>
    <div><div class="k">model calls</div><div class="v">{case['model']['calls']} · ${_e(case['model']['cost_usd'])}</div></div>
  </div>
  <p class="k-note">The demo clock runs one minute per rung and is labelled on every rung. The date beside it is the date the regulation gives. Real cases wait for the real date; nothing here pretends a week has passed.</p>
  {''.join(blocks)}
  <div class="k-cols">
    <div class="k-card"><h3>Evidence</h3><ul class="k-list">{evidence}</ul>
      {f'<h3 style="margin-top:18px">Unverified</h3><ul class="k-list">{unverified}</ul>' if unverified else ''}
    </div>
    <div class="k-card"><h3>Case folder</h3><ul class="k-list">{folder}</ul>
      <p class="k-hint">Backend {_e(store.kind)}. One numbered document per rung, in order.</p>
      <p class="k-hint"><a class="k-link" href="/api/evidence?case={_e(case['case_id'])}">/api/evidence</a> ·
      <a class="k-link" href="/site/index.html">judge page</a></p>
    </div>
  </div>"""
    return _shell("%s · Kaseka" % case["case_id"], "case page · %s" % case["label"], body)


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
    banner = f'<div class="k-banner">{_e(message)}</div>' if message else ""
    if getattr(store, "needs_reconnect", False):
        banner = (
            '<div class="k-banner warn">Reconnect Box. The grant lapsed, so the agent cannot file or read '
            "right now. The case in the folder is untouched.</div>"
        ) + banner
    # A failed submit keeps every word the person typed; nothing is thrown away.
    value = dict(NEW_CASE_DEFAULTS)
    for key, typed in (prefill or {}).items():
        if key in value and isinstance(typed, str):
            value[key] = typed

    body = f"""
  <p class="k-eyebrow"><i></i>paste only · no upload</p>
  <h1 class="k-h1">Open a case.</h1>
  <p class="k-lede">Paste the statement line and the merchant's reply. Everything the agent prints comes from
  one of those two places.</p>
  {banner}
  <form method="post" action="/new" class="k-formcard">
    <div class="k-row">
      <div class="k-field"><label for="consumer_name">Your name</label>
        <input id="consumer_name" name="consumer_name" value="{_e(value['consumer_name'])}"></div>
      <div class="k-field"><label for="creditor_name">Card issuer</label>
        <input id="creditor_name" name="creditor_name" value="{_e(value['creditor_name'])}"></div>
    </div>
    <div class="k-field"><label for="billing_inquiry_address">Billing inquiries address (printed on the statement)</label>
      <input id="billing_inquiry_address" name="billing_inquiry_address" value="{_e(value['billing_inquiry_address'])}"></div>
    <div class="k-row">
      <div class="k-field"><label for="merchant_name">Merchant</label>
        <input id="merchant_name" name="merchant_name" value="{_e(value['merchant_name'])}"></div>
      <div class="k-field"><label for="account_last4">Card last four</label>
        <input id="account_last4" name="account_last4" value="{_e(value['account_last4'])}"></div>
    </div>
    <div class="k-field"><label for="statement_line">Statement line, pasted exactly</label>
      <textarea id="statement_line" name="statement_line" rows="2">{_e(value['statement_line'])}</textarea></div>
    <div class="k-field"><label for="merchant_message">The merchant's reply, pasted exactly</label>
      <textarea id="merchant_message" name="merchant_message" rows="3">{_e(value['merchant_message'])}</textarea></div>
    <div class="k-row">
      <div class="k-field"><label for="amount">Amount</label>
        <input id="amount" name="amount" value="{_e(value['amount'])}"></div>
      <div class="k-field"><label for="statement_date">Statement date</label>
        <input id="statement_date" name="statement_date" value="{_e(value['statement_date'])}"></div>
    </div>
    <div class="k-row">
      <div class="k-field"><label for="merchant_message_date">Merchant reply date</label>
        <input id="merchant_message_date" name="merchant_message_date" value="{_e(value['merchant_message_date'])}"></div>
      <div class="k-field"><label for="notice_sent">Notice date</label>
        <input id="notice_sent" name="notice_sent" value="{_e(value['notice_sent'])}"></div>
    </div>
    <div class="k-field"><label for="instrument">Card type</label>
      <select id="instrument" name="instrument"><option value="credit"{_selected('credit', value['instrument'])}>credit card (Regulation Z)</option><option value="debit"{_selected('debit', value['instrument'])}>debit or prepaid (Regulation E, refused)</option></select>
      <p class="k-hint">The debit option is here so you can watch the rail refuse a case it cannot carry.</p>
    </div>
    <div class="k-actions"><button class="k-btn" type="submit">Build the case file</button>
      <span class="k-beat">the case lands in a Box folder you can open</span></div>
  </form>"""
    return _shell("New case · Kaseka", "paste only · no upload", body)


def case_error_page(message, case_id=None):
    """The smallest honest page: what went wrong, and that no case state is shown because none could be read."""
    label = f"Case {_e(case_id)}" if case_id else "This case"
    body = f"""
  <p class="k-eyebrow"><i></i>nothing shown that was not saved</p>
  <h1 class="k-h1">{label}</h1>
  <div class="k-banner bad">{_e(message)}</div>
  <p class="k-lede">The case folder could not be read, so this page shows none of its contents.
  Nothing here is a claim about what was saved.</p>
  <div class="k-actions"><a class="k-btn" href="/new">Start a new case</a>
    <a class="k-btn ghost" href="/site/index.html">Back to the case file</a></div>"""
    return _shell("Not saved · Kaseka", "nothing shown that was not saved", body)
