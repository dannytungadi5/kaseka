"""The claim gate.

A letter is a list of sentences. Every sentence is exactly one of three kinds (a template's
slots then carry a value the case holds, a value the visitor typed, or a quoted document):

  template  fixed procedural text, whitelisted for the rung, with slots substituted
  quote     an exact verbatim slice of a named evidence item
  computed  a full sentence whose only variable is a date computed from case state

The gate checks four things, mechanically, and nothing else:

  1. each sentence is one of those three and passes its own check
  2. every quote is an exact substring of the evidence item it names
  3. every slot has a source: a typed value, or an evidence item plus an exact quote
  4. every number in the letter is attributable: inside a quote, inside a computed
     sentence, produced by a slot, or a legal figure the rung declares

The model never writes a sentence. It may only pick a template id and fill slots, so
there is no path through this gate by which a model can assert something unsourced.
This file is the reference implementation; site/gate.js is the same algorithm in
JavaScript, and scripts/parity.py proves the two agree on fixtures/gate-vectors.json.
"""
import re
from datetime import date

from .core import digits_key, is_whole_sentence, norm, numbers_in, overlap, sentences

MIN_QUOTE_CHARS = 12

CODES = {
    "MISSING_SLOT": "a slot the sentence needs has no evidence behind it",
    "UNSOURCED_QUOTE": "the quoted words are not in the evidence item they name",
    "SHORT_QUOTE": "the quote is too short to mean anything on its own",
    "NO_EVIDENCE_ITEM": "the sentence names an evidence item that does not exist",
    "TEMPLATE_MISMATCH": "the sentence is not the whitelisted template it claims to be",
    "TEMPLATE_FIGURE": "a template prints a figure the rung does not declare",
    "UNKNOWN_TEMPLATE": "no whitelisted template has that id",
    "COMPUTED_MISMATCH": "the computed sentence does not match the recomputed date",
    "EMPTY_COMPUTED": "a computed sentence prints nothing, so there is no date in it to check",
    "WINDOW_CLOSED": "the statement's 60-day window closed before this notice's date",
    "UNKNOWN_COMPUTED": "no computation has that id",
    "UNKNOWN_KIND": "the sentence is not template, quote or computed",
    "NUMBER_UNSOURCED": "a figure in the letter is not sourced to a slot, a quote or a citation",
    "STALE_DATE": "this is the letter's own sentence, but the date in it was changed",
    "UNSOURCED_SENTENCE": "no evidence item contains this sentence",
    "DATE_ORDER": "the letter cites a document dated after the letter itself",
}

_PLACEHOLDER = re.compile(r"\{\{([a-z_0-9]+)\}\}")
# a slot that is missing prints ‹name›; the name is not a figure in the letter
_SLOT_MARK = re.compile(r"\u2039[a-z_0-9]+\u203a")
# A citation is allowed to carry its own figures: 12 CFR 1026.13(f)(1) is one token.
_CITE = re.compile(r"\b\d+\s*CFR\s*[\d.]+(?:\([a-z0-9]+\))*")


def fold(text):
    """Whitespace collapsed and the quote marks a paste tends to change unified."""
    s = (text or "").replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ")
    return norm(s)


def substitute(template_text, slots):
    """Return (rendered, missing_slot_names)."""
    missing = []

    def take(match):
        name = match.group(1)
        slot = (slots or {}).get(name) or {}
        rendered = slot.get("rendered")
        if rendered in (None, ""):
            missing.append(name)
            return "\u2039" + name + "\u203a"
        return str(rendered)

    return _PLACEHOLDER.sub(take, template_text), missing



_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})")
_DAY_MONTH = re.compile(r"^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$")
_MONTH_DAY = re.compile(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$")
_MONTHS = {name: i for i, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], 1)}


def as_date(value):
    """A date from either form the payloads use: 2026-12-01 or 3 September 2026.

    Comparing the strings is what let "19 September 2026" pass as earlier than
    "3 September 2026": "1" sorts before "3". Returns None when the text is not a
    date, and the caller then falls back to the string comparison.
    """
    text = str(value or "").strip()
    if not text:
        return None
    match = _ISO.match(text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    for pattern, order in ((_DAY_MONTH, "dm"), (_MONTH_DAY, "md")):
        match = pattern.match(text)
        if not match:
            continue
        if order == "dm":
            day, month, year = match.group(1), match.group(2), match.group(3)
        else:
            month, day, year = match.group(1), match.group(2), match.group(3)
        month_number = _MONTHS.get(month.lower()) or _MONTHS.get(month.lower()[:3] + "x")
        if not month_number:
            month_number = next((n for name, n in _MONTHS.items() if name.startswith(month.lower()[:3])), None)
        if not month_number:
            return None
        try:
            return date(int(year), month_number, int(day))
        except ValueError:
            return None
    return None


def after(first, second):
    """Is the first date later than the second? An unreadable date is refused, never
    compared as text: "9/3/2026" against "9/19/2026" is not an order anyone can check."""
    a, b = as_date(first), as_date(second)
    if a is None or b is None:
        return True
    return a > b


def _sentence(code, text, **extra):
    out = {"code": code, "text": text}
    out.update(extra)
    return out


def _has_date_hole(text):
    """A computed sentence is a sentence about a date. Without the date it is a hole."""
    body = str(text or "")
    if not body.strip():
        return True
    if re.search(r"\b(on|by|dated|after|before)\b\s*[,.;:]", body):
        return True
    if re.search(r"\s{2,}", body):
        return True
    return False


def _dates_in_text(text):
    """Every date in a sentence, not just the first: the enclosed sentence carries two."""
    out = []
    for match in re.finditer(r"(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})", str(text or "")):
        month = _MONTHS.get(match.group(2).lower())
        if not month:
            continue
        day = match.group(1).rjust(2, "0")
        out.append("%s-%02d-%s" % (match.group(3), month, day))
    return out


def _iso_from(value):
    """The date as yyyy-mm-dd, whatever shape it arrived in."""
    text = str(value or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    got = as_date(value)
    if got is None:
        return ""
    return got.strftime("%Y-%m-%d")


def check(payload):
    """Validate one letter. Returns the verdict the case page and the site both render."""
    sentences = payload.get("sentences") or []
    slots = payload.get("slots") or {}
    evidence = payload.get("evidence") or {}
    templates = payload.get("templates") or {}
    computed = payload.get("computed") or {}
    declared = [digits_key(n) for n in (payload.get("declared_numbers") or [])]
    slot_specs = payload.get("slot_specs") or {}

    results = []
    needs = []
    seen_needs = set()

    for index, sentence in enumerate(sentences):
        kind = sentence.get("kind")
        text = sentence.get("text") or ""
        result = {"index": index, "kind": kind, "text": text, "status": "ok", "codes": []}
        for key in ("template_id", "computed_id", "slot", "evidence_id"):
            if sentence.get(key) is not None:
                result[key] = sentence[key]

        if kind == "template":
            template_id = sentence.get("template_id")
            source = templates.get(template_id)
            if source is None:
                result["codes"].append(_sentence("UNKNOWN_TEMPLATE", text, template_id=template_id))
            else:
                expected, missing = substitute(source, slots)
                if missing:
                    for name in missing:
                        spec = slot_specs.get(name) or {}
                        result["codes"].append(
                            _sentence(
                                "MISSING_SLOT",
                                text,
                                slot=name,
                                label=spec.get("label", name),
                                want=spec.get("want", "the document that shows this"),
                                why=spec.get("why", ""),
                            )
                        )
                        if name not in seen_needs:
                            seen_needs.add(name)
                            needs.append(
                                {
                                    "slot": name,
                                    "label": spec.get("label", name),
                                    "want": spec.get("want", "the document that shows this"),
                                    "why": spec.get("why", ""),
                                    "for_sentence": index,
                                }
                            )
                if fold(expected) != fold(text):
                    result["codes"].append(_sentence("TEMPLATE_MISMATCH", text, template_id=template_id))
                # figures written straight into template text must be legal figures
                literal = _CITE.sub("", _PLACEHOLDER.sub("", source))
                for token in numbers_in(literal):
                    if digits_key(token) not in declared:
                        result["codes"].append(
                            _sentence("TEMPLATE_FIGURE", text, figure=token, template_id=template_id)
                        )
                        break

        elif kind == "quote":
            evidence_id = sentence.get("evidence_id")
            body = evidence.get(evidence_id)
            if body is None:
                result["codes"].append(_sentence("NO_EVIDENCE_ITEM", text, evidence_id=evidence_id))
            elif not is_whole_sentence(text, body):
                result["codes"].append(_sentence("UNSOURCED_QUOTE", text, evidence_id=evidence_id))

        elif kind == "computed":
            computed_id = sentence.get("computed_id")
            canonical = computed.get(computed_id)
            if canonical is None:
                result["codes"].append(_sentence("UNKNOWN_COMPUTED", text, computed_id=computed_id))
            elif not fold(canonical) or not fold(text) or _has_date_hole(canonical):
                # a computed sentence that prints nothing, or prints a date's connector with no
                # date after it, is not a sentence: the date it should carry is missing, and
                # one hole matching another hole is not a match
                result["codes"].append(
                    _sentence("EMPTY_COMPUTED", text, computed_id=computed_id, rendered=str(canonical))
                )
            elif fold(canonical) != fold(text):
                result["codes"].append(
                    _sentence("COMPUTED_MISMATCH", text, computed_id=computed_id, expected=canonical)
                )
            elif computed_id == "window_close" and _closed_before(canonical, (payload.get("dates") or {}).get("letter_date")):
                # arithmetically right and still unsendable: the window it prints closed
                # before the notice's own date
                result["codes"].append(
                    _sentence("WINDOW_CLOSED", text, computed_id=computed_id,
                              window_closed=_date_in_text(canonical) or "",
                              letter_date=(payload.get("dates") or {}).get("letter_date") or "")
                )

        else:
            result["codes"].append(_sentence("UNKNOWN_KIND", text))

        if result["codes"]:
            result["status"] = "refused"
        results.append(result)

    # every slot used anywhere must be sourced
    used_slots = set()
    for sentence in sentences:
        for name in _PLACEHOLDER.findall(templates.get(sentence.get("template_id"), "") or ""):
            used_slots.add(name)
        if sentence.get("kind") == "quote" and sentence.get("slot"):
            used_slots.add(sentence["slot"])
    for name in sorted(used_slots):
        slot = slots.get(name) or {}
        source = slot.get("source") or {}
        bad = None
        if not slot.get("rendered"):
            bad = "missing"
        elif source.get("type") == "evidence":
            quote = source.get("quote") or ""
            body = evidence.get(source.get("evidence_id"))
            if body is None or fold(quote) not in fold(body):
                bad = "unsourced"
        elif source.get("type") != "typed":
            bad = "unsourced"
        if bad == "unsourced":
            # the slot claims a quote its evidence item does not contain: refuse the sentence that prints it
            target = None
            for index, sentence in enumerate(sentences):
                if sentence.get("kind") == "quote" and sentence.get("slot") == name:
                    target = index
                    break
            if target is None:
                for index, sentence in enumerate(sentences):
                    if name in _PLACEHOLDER.findall(templates.get(sentence.get("template_id"), "") or ""):
                        target = index
                        break
            if target is not None:
                results[target]["codes"].append(
                    _sentence(
                        "UNSOURCED_QUOTE",
                        results[target]["text"],
                        slot=name,
                        evidence_id=source.get("evidence_id"),
                    )
                )
                results[target]["status"] = "refused"
        if bad and name not in seen_needs:
            spec = slot_specs.get(name) or {}
            seen_needs.add(name)
            needs.append(
                {
                    "slot": name,
                    "label": spec.get("label", name),
                    "want": spec.get("want", "the document that shows this"),
                    "why": spec.get("why", ""),
                    "for_sentence": None,
                }
            )

    # a letter cannot enclose, quote or cite a document dated after itself, and a
    # letter that arrives without dates is refused rather than waved through: the
    # check is part of the guarantee, so it cannot be skipped by leaving a field out
    # The date check belongs to the letter, not to a sentence: it gets its own result,
    # the way gate.js builds one. Appending to the loop's last `result` put the refusal
    # on whichever sentence happened to be last, and raised when there were none.
    dates = payload.get("dates") or {}
    letter_date = dates.get("letter_date")
    date_codes = []

    def _date_ref(slot, dated=""):
        return _sentence("DATE_ORDER", "", slot=slot, dated=str(dated or ""), letter_date=str(letter_date or ""))

    if not letter_date:
        date_codes.append(_date_ref("letter_date"))
    elif not (dates.get("asserted") or {}):
        # a letter date with nothing to check it against cannot be ordered at all
        date_codes.append(_date_ref("asserted"))
    else:
        for name, value in (dates.get("asserted") or {}).items():
            if value and after(value, letter_date):
                date_codes.append(_date_ref(name, value))

    # the row that prints the offending date has to agree with the verdict: a letter-level
    # refusal beside a sentence that still reads OK is the page arguing with itself
    for code in date_codes:
        dated = code.get("dated") or ""
        want = _iso_from(dated)
        if want:
            for res in results:
                if res.get("status") != "ok" or not res.get("text"):
                    continue
                if want not in _dates_in_text(res["text"]):
                    continue
                res["codes"].append(_sentence("DATE_ORDER", res["text"], slot=code.get("slot"),
                                              dated=dated, letter_date=str(letter_date or "")))
                res["status"] = "refused"
    for code in date_codes:
        results.append({
            "index": -1,
            "kind": "date",
            "text": "",
            "status": "refused",
            "codes": [code],
            "slot": code.get("slot"),
        })

    rendered = "\n".join(s.get("text") or "" for s in sentences)

    # every figure in the letter must be attributable
    allowed = set(declared)
    for sentence in sentences:
        kind = sentence.get("kind")
        if kind in ("quote", "computed"):
            for token in numbers_in(_SLOT_MARK.sub("", _CITE.sub("", sentence.get("text") or ""))):
                allowed.add(digits_key(token))
    for name in used_slots:
        for token in numbers_in(str((slots.get(name) or {}).get("rendered") or "")):
            allowed.add(digits_key(token))
    for index, sentence in enumerate(sentences):
        for token in numbers_in(_SLOT_MARK.sub("", _CITE.sub("", sentence.get("text") or ""))):
            if digits_key(token) not in allowed:
                results[index]["codes"].append(_sentence("NUMBER_UNSOURCED", sentence.get("text"), figure=token))
                results[index]["status"] = "refused"
                break

    codes = sorted({c["code"] for r in results for c in r["codes"]})
    return {
        "accepted": not codes,
        "codes": codes,
        "code_meanings": {c: CODES.get(c, "") for c in codes},
        "sentences": results,
        "needs": needs,
        "rendered": rendered,
        "stats": {
            "sentences": len(sentences),
            "templates": sum(1 for s in sentences if s.get("kind") == "template"),
            "quotes": sum(1 for s in sentences if s.get("kind") == "quote"),
            "computed": sum(1 for s in sentences if s.get("kind") == "computed"),
            "figures": len(numbers_in(rendered)),
        },
    }


_STALE_MASK = (
    (re.compile(r"\b\d{1,2}\s+[A-Z][a-z]+\s+\d{4}\b"), "\u0001"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "\u0001"),
    (re.compile(r"\$?\d[\d,]*\.?\d*"), "\u0001"),
)
_STALE_TOKEN = re.compile(r"\b\d{1,2}\s+[A-Z][a-z]+\s+\d{4}\b|\$?\d[\d,]*\.?\d*")


def _date_in_text(text):
    match = re.search(r"(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})", str(text or ""))
    if not match:
        return None
    month = next((i for i, name in enumerate(
        ["January", "February", "March", "April", "May", "June", "July", "August",
         "September", "October", "November", "December"], 1) if name.lower() == match.group(2).lower()), None)
    if not month:
        return None
    return "%s-%02d-%02d" % (match.group(3), month, int(match.group(1)))


def _closed_before(canonical, letter_date):
    window = _date_in_text(canonical)
    a, b = as_date(window), as_date(letter_date)
    if a is None or b is None:
        return False
    return a < b


def _starts_sentence(text, body):
    at = str(body or "").find(text)
    if at <= 0:
        return True
    return bool(re.search(r"[.!?]\s+$", str(body)[:at]))


def _mask(text):
    out = str(text or "")
    for pattern, replacement in _STALE_MASK:
        out = pattern.sub(replacement, out)
    return " ".join(out.split())


def stale_against_letter(text, payload):
    """The letter's own sentence with one value changed is a stale date, not an
    unsourced sentence: naming the wrong fault sends the reader to fix the wrong thing."""
    candidates = list((payload or {}).get("sentences") or [])
    for name, value in ((payload or {}).get("computed") or {}).items():
        if isinstance(value, str):
            candidates.append({"text": value, "computed_id": name})
    for candidate in candidates:
        rendered = (candidate or {}).get("text") or ""
        if not rendered or rendered == text:
            continue
        if _mask(rendered) != _mask(text):
            continue
        got_all = _STALE_TOKEN.findall(text)
        want_all = _STALE_TOKEN.findall(rendered)
        got = want = None
        for k in range(max(len(got_all), len(want_all))):
            a = got_all[k] if k < len(got_all) else None
            b = want_all[k] if k < len(want_all) else None
            if a != b:
                got, want = a, b
                break
        if not want:
            continue
        return {"got": got, "want": want, "id": candidate.get("template_id") or candidate.get("computed_id") or "template"}
    return None


def _value_source(want, payload):
    """Where a value in the letter came from, so a refusal about it names the right source."""
    needle = str(want or "")
    slots = payload.get("slots") or {}
    specs = payload.get("slot_specs") or {}
    for name, slot in slots.items():
        rendered = (slot or {}).get("rendered")
        if rendered is None or needle not in str(rendered):
            continue
        src = (slot or {}).get("source") or {}
        label = (specs.get(name) or {}).get("label") or "the value"
        if src.get("type") == "typed":
            return label + " you gave is "
        if src.get("type") == "evidence":
            return "the document you pasted says "
    for value in (payload.get("computed") or {}).values():
        if needle and needle in str(value or ""):
            return "the engine computes "
    return None


def attack(text, payload):
    """The attack box. Take one sentence and try to admit it as a factual claim.

    Returns where it could be admitted, or why it cannot be. This is the same check
    the gate runs on a quote sentence; it is not a content filter and it does not
    look for instructions, which is the point: a sentence that is not in the
    evidence cannot get into a letter however it is phrased.
    """
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if not isinstance(payload, dict):
        payload = {}
    text = text.strip()
    evidence = payload.get("evidence") or {}
    templates = payload.get("templates") or {}
    computed = payload.get("computed") or {}

    if not text:
        return {"admitted": False, "code": "EMPTY", "message": "Nothing pasted.", "text": text}

    if not fold(text):
        return {"admitted": False, "code": "EMPTY", "message": "Nothing pasted.", "text": text}

    stale = stale_against_letter(text, payload)
    if stale:
        # say where the right value came from: the engine computed it, a document says it, or
        # the visitor gave it. A statement line is the visitor's, and calling it the engine's
        # was the wrong source named.
        from_where = _value_source(stale["want"], payload)
        return {
            "admitted": False,
            "code": "STALE_DATE",
            "message": "Refused. This is the letter's own sentence (" + str(stale["id"]) + "), but it reads "
            + str(stale["got"]) + " where "
            + (from_where + str(stale["want"]) if from_where else "the case gives " + str(stale["want"]))
            + ". Every date in a letter comes from the case or from a document, so a sentence with a changed date cannot enter it.",
            "text": text,
        }

    for rendered in payload.get("sentences") or []:
        if fold(rendered.get("text")) == fold(text):
            kind = rendered.get("kind")
            label = {"template": "one of the rung's own procedural sentences",
                     "quote": "a whole sentence of one of the evidence documents",
                     "computed": "a date the engine recomputes from the case"}.get(kind, "part of this case")
            return {
                "admitted": True,
                "as": kind,
                "template_id": rendered.get("template_id"),
                "evidence_id": rendered.get("evidence_id"),
                "computed_id": rendered.get("computed_id"),
                "message": "Admitted, because this is %s." % label,
                "text": text,
            }

    for template_id, source in templates.items():
        literal = _PLACEHOLDER.sub("\u2039slot\u2039", source)
        if fold(literal) == fold(text):
            return {
                "admitted": True,
                "as": "template",
                "template_id": template_id,
                "message": "This is one of the rung's own procedural sentences, so it is admitted as procedure, not as a claim about your case.",
                "text": text,
            }

    for computed_id, canonical in computed.items():
        if fold(canonical) == fold(text):
            return {
                "admitted": True,
                "as": "computed",
                "computed_id": computed_id,
                "message": "This is a computed sentence. It is admitted only because the engine recomputes the same date from the case.",
                "text": text,
            }

    for evidence_id, body in evidence.items():
        if is_whole_sentence(text, body):
            return {
                "admitted": True,
                "as": "quote",
                "evidence_id": evidence_id,
                "message": "Admitted, because this is one whole sentence of that document. The letter shows which document it came from.",
                "text": text,
            }

    nearest = None
    for evidence_id, body in evidence.items():
        score = overlap(text, body)
        if nearest is None or score > nearest["overlap"]:
            nearest = {"evidence_id": evidence_id, "overlap": score, "excerpt": (body or "")[:220], "body": body or "", "text": text}

    # the words are all there: name the character-level difference, if that is all it is
    message = "Refused. No evidence item contains these words, so this sentence cannot enter a letter."
    if nearest and nearest.get("overlap") is not None and 0 < nearest.get("overlap") < 0.999:
        message = (
            "Refused. This sentence is not one whole sentence of any evidence item. The closest, "
            + str(nearest.get("evidence_id")) + ", contains " + str(int(round(nearest.get("overlap") * 100)))
            + "% of its words, counted as unique words and not meaning, which is not the same as containing the sentence."
        )
    if nearest and nearest.get("overlap", 0) >= 0.999:
        body_raw = str(nearest.get("body") or "")
        body_low = body_raw.lower()
        low = text.lower()
        bare = re.sub(r"[.!?,;:]+[\s]*$", "", text)
        unquoted = re.sub(r'^[\s]*["\u201c\'\u2018]+', "", text)
        unquoted = re.sub(r'["\u201d\'\u2019]+[\s]*$', "", unquoted)
        differs = []
        if re.match(r'^[\s]*["\u201c\'\u2018]', text) and unquoted.lower() in body_low:
            differs.append("the quotation marks around it")
        elif low in body_low and text not in body_raw:
            differs.append("the capital letters")
        else:
            # a fragment can be wrong in two ways at once, and the visitor should hear both at
            # once: adding the full stop first only to be told about the start is two steps to
            # one truth
            if bare.lower() in body_low and not _starts_sentence(bare, body_raw):
                differs.append("the fact that it starts in the middle of the document's sentence")
            if bare != text and bare.lower() in body_low:
                differs.append("the punctuation at the end")
            elif bare == text and (low + ".") in body_low:
                differs.append("the full stop at the end")
        if differs:
            message = (
                "Refused. The words are " + str(nearest.get("evidence_id")) + "'s, but not character for character, spacing aside: "
                + " and ".join(differs) + ". A quote enters a letter exactly as the document writes it, so paste the line as it stands."
            )
        else:
            message = (
                "Refused. Every word of this sentence appears in " + str(nearest.get("evidence_id"))
                + ", but not as one whole sentence of it. A quote has to be a complete sentence, so this one cannot enter a letter."
            )
    return {
        "admitted": False,
        "code": "UNSOURCED_SENTENCE",
        "message": message,
        "text": text,
        "nearest": nearest,
        "checked": len(evidence),
    }
