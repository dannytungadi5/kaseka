/* The claim gate, in the browser.
 *
 * This is the same algorithm as kaseka/gate.py. The judge page runs it so the
 * attack box works with no server and no Sprite, and scripts/parity.py runs both
 * implementations over the same vectors to prove they agree.
 *
 * A letter is a list of sentences. Every sentence is a template (whitelisted
 * procedural text with slots), a quote (an exact slice of one evidence item), or
 * a computed sentence (a date the engine recomputes). Anything else is refused.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.KasekaGate = api;
})(typeof self !== "undefined" ? self : this, function () {
  var MIN_QUOTE_CHARS = 12;
  var PLACEHOLDER = /\{\{([a-z_0-9]+)\}\}/g;
  // a slot that is missing prints ‹name›; the name is not a figure in the letter
  var SLOT_MARK = /\u2039[a-z_0-9]+\u203a/g;
  var CITE = /\b\d+\s*CFR\s*[\d.]+(?:\([a-z0-9]+\))*/g;
  var NUM = /\d[\d,]*(?:\.\d+)?/g;

  var CODES = {
    MISSING_SLOT: "a slot the sentence needs has no evidence behind it",
    STALE_DATE: "this is the letter's own sentence, but the date in it was changed",
    UNSOURCED_QUOTE: "the quoted words are not in the evidence item they name",
    SHORT_QUOTE: "the quote is too short to mean anything on its own",
    NO_EVIDENCE_ITEM: "the sentence names an evidence item that does not exist",
    TEMPLATE_MISMATCH: "the sentence is not the whitelisted template it claims to be",
    TEMPLATE_FIGURE: "a template prints a figure the rung does not declare",
    UNKNOWN_TEMPLATE: "no whitelisted template has that id",
    COMPUTED_MISMATCH: "the computed sentence does not match the recomputed date",
    EMPTY_COMPUTED: "a computed sentence prints nothing, so there is no date in it to check",
    WINDOW_CLOSED: "the statement's 60-day window closed before this notice's date",
    UNKNOWN_COMPUTED: "no computation has that id",
    UNKNOWN_KIND: "the sentence is not template, quote or computed",
    NUMBER_UNSOURCED: "a figure in the letter is not sourced to a slot, a quote or a citation",
    UNSOURCED_SENTENCE: "no evidence item contains this sentence",
    DATE_ORDER: "the letter cites a document dated after the letter itself"
  };

  function sentences(text) {
    var body = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
    if (!body) return [];
    // split without lookbehind: older Safari and iOS either reject the syntax or the
    // regex silently never matches, and a sentence splitter does not need it
    var parts = [];
    var rest = String(body);
    while (rest.length) {
      var cut = -1;
      for (var i = 0; i < rest.length - 1; i++) {
        if ((rest[i] === "." || rest[i] === "!" || rest[i] === "?") && /\s/.test(rest[i + 1]) && /[A-Z"\u201c(0-9$]/.test(rest[i + 2] || "")) {
          cut = i + 1;
          break;
        }
      }
      if (cut === -1) break;
      parts.push(rest.slice(0, cut));
      rest = rest.slice(cut).replace(/^\s+/, "");
    }
    if (rest.length) parts.push(rest);
    return parts.map(function (part) {
      return part.trim();
    }).filter(Boolean);
  }

  /* A quote is admitted only when it is one whole sentence of the source, start to
     end. A fragment can invert the meaning of the sentence it was cut from, so
     length is not the test; sentence boundaries are. */
  function isWholeSentence(quote, source) {
    var quoted = sentences(quote);
    if (!quoted.length) return false;
    var whole = sentences(source);
    var width = quoted.length;
    for (var start = 0; start + width <= whole.length; start++) {
      var same = true;
      for (var i = 0; i < width; i++) {
        if (fold(whole[start + i]) !== fold(quoted[i])) { same = false; break; }
      }
      if (same) return true;
    }
    return false;
  }

  function fold(text) {
    var s = String(text == null ? "" : text);
    s = s.replace(/\u2018|\u2019/g, "'").replace(/\u201c|\u201d/g, '"').replace(/\u00a0/g, " ");
    return s.replace(/\s+/g, " ").trim();
  }

  function numbersIn(text) {
    return String(text == null ? "" : text).match(NUM) || [];
  }

  function digitsKey(token) {
    return String(token).replace(/,/g, "");
  }

  /* The refusal has to say what actually failed. If the words do appear, the
     reason is that they are not one whole sentence of the document, and the
     message says so instead of claiming none of the words are there. */
  function startsSentence(text, body) {
    var at = String(body).indexOf(text);
    if (at <= 0) return true;
    var before = String(body).slice(0, at);
    return /[.!?]\s+$/.test(before);
  }

  // A sentence the letter itself prints, with one date or figure changed, is not an
  // unsourced sentence: it is the engine's own sentence with a stale value, and saying
  // "no evidence contains these words" about it names the wrong fault.
  // does the date printed in this sentence fall before the letter's own date?
  function dateInText(text) {
    var m = /(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})/.exec(String(text || ""));
    if (!m) return null;
    var month = monthNumber(m[2]);
    if (!month) return null;
    return m[3] + "-" + (month < 10 ? "0" : "") + month + "-" + (m[1].length === 1 ? "0" + m[1] : m[1]);
  }

  // every date in a sentence, not just the first: the enclosed sentence carries the
  // statement's date and the reply's, and checking only the first let the second through
  function datesInText(text) {
    var out = [], m, body = String(text || "");
    var re = /(\d{1,2})\s+([A-Z][a-z]+)\s+(\d{4})/g;
    while ((m = re.exec(body))) {
      var month = monthNumber(m[2]);
      if (!month) continue;
      out.push(m[3] + "-" + (month < 10 ? "0" : "") + month + "-" + (m[1].length === 1 ? "0" + m[1] : m[1]));
    }
    return out;
  }

  function closedBefore(canonical, letterDate) {
    var windowDate = dateInText(canonical);
    var a = asDate(windowDate), b = asDate(letterDate);
    if (a === null || b === null) return false;
    return a < b;
  }

  function staleAgainstLetter(text, payload) {
    var rendered = ((payload && payload.sentences) || []).slice();
    var computedMap = (payload && payload.computed) || {};
    Object.keys(computedMap).forEach(function (id) {
      if (typeof computedMap[id] === "string") rendered.push({ text: computedMap[id], computed_id: id });
    });
    var mask = function (value) {
      return String(value == null ? "" : value)
        .replace(/\b\d{1,2}\s+[A-Z][a-z]+\s+\d{4}\b/g, "\u0001")
        .replace(/\b\d{4}-\d{2}-\d{2}\b/g, "\u0001")
        .replace(/\$?\d[\d,]*\.?\d*/g, "\u0001")
        .replace(/\s+/g, " ")
        .trim();
    };
    for (var i = 0; i < rendered.length; i++) {
      var candidate = rendered[i];
      if (!candidate || !candidate.text) continue;
      if (candidate.text === text) continue;
      if (mask(candidate.text) !== mask(text)) continue;
      var TOKEN = /\b\d{1,2}\s+[A-Z][a-z]+\s+\d{4}\b|\$?\d[\d,]*\.?\d*/g;
      var gotAll = String(text).match(TOKEN) || [];
      var wantAll = String(candidate.text).match(TOKEN) || [];
      var got = null, want = null;
      for (var k = 0; k < Math.max(gotAll.length, wantAll.length); k++) {
        if (gotAll[k] !== wantAll[k]) { got = gotAll[k]; want = wantAll[k]; break; }
      }
      if (!want) continue;
      return { got: got, want: want, id: candidate.template_id || candidate.computed_id || "template" };
    }
    return null;
  }

  function nearestMessage(nearest) {
    if (!nearest || !nearest.overlap) {
      return "Refused. No evidence item contains these words, so this sentence cannot enter a letter.";
    }
    if (nearest.overlap >= 0.999) {
      // the words are all there: name the character-level difference, if that is all it is
      var bodyRaw = String(nearest.body || "");
      var bodyLow = bodyRaw.toLowerCase();
      var t = String(nearest.text == null ? "" : nearest.text);
      var low = t.toLowerCase();
      var bare = t.replace(/[.!?,;:]+[\s]*$/, "");
      var unquoted = t.replace(/^[\s]*["\u201c'\u2018]+/, "").replace(/["\u201d'\u2019]+[\s]*$/, "");
      var differs = [];
      if (/^[\s]*["\u201c'\u2018]/.test(t) && bodyLow.indexOf(unquoted.toLowerCase()) >= 0) {
        differs.push("the quotation marks around it");
      } else if (bodyLow.indexOf(low) >= 0 && bodyRaw.indexOf(t) < 0) {
        // the words are there in some other casing: that is the whole difference
        differs.push("the capital letters");
      } else {
        // a fragment can be wrong in two ways at once, and the visitor should hear both at
        // once: adding the full stop first only to be told about the start is two steps to
        // one truth
        if (bodyLow.indexOf(bare.toLowerCase()) >= 0 && !startsSentence(bare, bodyRaw)) {
          differs.push("the fact that it starts in the middle of the document's sentence");
        }
        if (bare !== t && bodyLow.indexOf(bare.toLowerCase()) >= 0) {
          differs.push("the punctuation at the end");
        } else if (bare === t && bodyLow.indexOf(low + ".") >= 0) {
          differs.push("the full stop at the end");
        }
      }
      if (differs.length) {
        return "Refused. The words are " + nearest.evidence_id + "'s, but not character for character, spacing aside: " +
          differs.join(" and ") + ". A quote enters a letter exactly as the document writes it, so paste the line as it stands.";
      }
      return "Refused. Every word of this sentence appears in " + nearest.evidence_id +
        ", but not as one whole sentence of it. A quote has to be a complete sentence, so this one cannot enter a letter.";
    }
    return "Refused. This sentence is not one whole sentence of any evidence item. The closest, " +
      nearest.evidence_id + ", contains " + Math.round(nearest.overlap * 100) +
      "% of its words, counted as unique words and not meaning, which is not the same as containing the sentence.";
  }

  function overlap(a, b) {
    var ta = {}, tb = {}, i;
    var wa = String(a == null ? "" : a).toLowerCase().match(/[a-z0-9']+/g) || [];
    var wb = String(b == null ? "" : b).toLowerCase().match(/[a-z0-9']+/g) || [];
    if (!wa.length) return 0;
    for (i = 0; i < wa.length; i++) ta[wa[i]] = 1;
    for (i = 0; i < wb.length; i++) tb[wb[i]] = 1;
    var hit = 0, total = 0;
    for (var key in ta) { total++; if (tb[key]) hit++; }
    return total ? Math.round((hit / total) * 1000) / 1000 : 0;
  }

  function substitute(templateText, slots) {
    var missing = [];
    var rendered = String(templateText).replace(PLACEHOLDER, function (_m, name) {
      var slot = (slots || {})[name] || {};
      var value = slot.rendered;
      if (value === null || value === undefined || value === "") {
        missing.push(name);
        return "\u2039" + name + "\u203a";
      }
      return String(value);
    });
    return { rendered: rendered, missing: missing };
  }

  // Dates arrive as 2026-12-01 or as 3 September 2026. Comparing the strings let
  // "19 September 2026" pass as earlier than "3 September 2026"; parse them instead.
  var MONTHS = {january:1,february:2,march:3,april:4,may:5,june:6,july:7,august:8,september:9,october:10,november:11,december:12};
  function monthNumber(word) {
    var w = String(word || "").toLowerCase().replace(/\.$/, "");
    if (MONTHS[w]) return MONTHS[w];
    for (var name in MONTHS) if (name.indexOf(w) === 0) return MONTHS[name];
    return 0;
  }
  function asDate(value) {
    var text = String(value == null ? "" : value).trim();
    if (!text) return null;
    var m = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
    if (m) return Date.UTC(+m[1], +m[2] - 1, +m[3]);
    m = text.match(/^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$/);
    if (m) { var a = monthNumber(m[2]); if (a) return Date.UTC(+m[3], a - 1, +m[1]); }
    m = text.match(/^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$/);
    if (m) { var b = monthNumber(m[1]); if (b) return Date.UTC(+m[3], b - 1, +m[2]); }
    return null;
  }
  function after(first, second) {
    var a = asDate(first), b = asDate(second);
    // a date that cannot be read is refused, not compared as text
    if (a === null || b === null) return true;
    return a > b;
  }

  function ref(code, text, extra) {
    var out = { code: code, text: text };
    if (extra) for (var k in extra) out[k] = extra[k];
    return out;
  }

  function check(payload) {
    payload = payload || {};
    var sentences = payload.sentences || [];
    var slots = payload.slots || {};
    var evidence = payload.evidence || {};
    var templates = payload.templates || {};
    var computed = payload.computed || {};
    var slotSpecs = payload.slot_specs || {};
    var declared = (payload.declared_numbers || []).map(digitsKey);

    var results = [], needs = [], seen = {}, i, j, name;

    for (i = 0; i < sentences.length; i++) {
      var s = sentences[i];
      var kind = s.kind;
      var text = s.text || "";
      var result = { index: i, kind: kind, text: text, status: "ok", codes: [] };
      ["template_id", "computed_id", "slot", "evidence_id"].forEach(function (key) {
        if (s[key] !== undefined && s[key] !== null) result[key] = s[key];
      });

      if (kind === "template") {
        var source = templates[s.template_id];
        if (source === undefined) {
          result.codes.push(ref("UNKNOWN_TEMPLATE", text, { template_id: s.template_id }));
        } else {
          var sub = substitute(source, slots);
          if (sub.missing.length) {
            for (j = 0; j < sub.missing.length; j++) {
              name = sub.missing[j];
              var spec = slotSpecs[name] || {};
              result.codes.push(ref("MISSING_SLOT", text, {
                slot: name,
                label: spec.label || name,
                want: spec.want || "the document that shows this",
                why: spec.why || ""
              }));
              if (!seen[name]) {
                seen[name] = 1;
                needs.push({ slot: name, label: spec.label || name, want: spec.want || "the document that shows this", why: spec.why || "", for_sentence: i });
              }
            }
          }
          if (fold(sub.rendered) !== fold(text)) {
            result.codes.push(ref("TEMPLATE_MISMATCH", text, { template_id: s.template_id }));
          }
          var literal = String(source).replace(PLACEHOLDER, "").replace(CITE, "");
          var figs = numbersIn(literal);
          for (j = 0; j < figs.length; j++) {
            if (declared.indexOf(digitsKey(figs[j])) < 0) {
              result.codes.push(ref("TEMPLATE_FIGURE", text, { figure: figs[j], template_id: s.template_id }));
              break;
            }
          }
        }
      } else if (kind === "quote") {
        var body = evidence[s.evidence_id];
        if (body === undefined) {
          result.codes.push(ref("NO_EVIDENCE_ITEM", text, { evidence_id: s.evidence_id }));
        } else if (!isWholeSentence(text, body)) {
          result.codes.push(ref("UNSOURCED_QUOTE", text, { evidence_id: s.evidence_id }));
        }
      } else if (kind === "computed") {
        var canonical = computed[s.computed_id];
        if (canonical === undefined) {
          result.codes.push(ref("UNKNOWN_COMPUTED", text, { computed_id: s.computed_id }));
        } else if (!fold(canonical) || !fold(text) || hasDateHole(canonical)) {
          // a computed sentence that prints nothing, or prints a date's connector with no
          // date after it, is not a sentence: the date it should carry is missing, and one
          // hole matching another hole is not a match
          result.codes.push(ref("EMPTY_COMPUTED", text, { computed_id: s.computed_id, rendered: String(canonical) }));
        } else if (fold(canonical) !== fold(text)) {
          result.codes.push(ref("COMPUTED_MISMATCH", text, { computed_id: s.computed_id, expected: canonical }));
        } else if (s.computed_id === "window_close" && closedBefore(canonical, (payload.dates || {}).letter_date)) {
          // the sentence is arithmetically right and the letter still cannot be sent: the
          // window it prints closed before the notice's own date
          result.codes.push(ref("WINDOW_CLOSED", text, {
            computed_id: s.computed_id,
            window_closed: dateInText(canonical),
            letter_date: (payload.dates || {}).letter_date || ""
          }));
        }
      } else {
        result.codes.push(ref("UNKNOWN_KIND", text));
      }

      if (result.codes.length) result.status = "refused";
      results.push(result);
    }

    var used = {};
    for (i = 0; i < sentences.length; i++) {
      var tpl = templates[sentences[i].template_id] || "";
      var m;
      PLACEHOLDER.lastIndex = 0;
      while ((m = PLACEHOLDER.exec(tpl))) used[m[1]] = 1;
      if (sentences[i].kind === "quote" && sentences[i].slot) used[sentences[i].slot] = 1;
    }
    var usedNames = Object.keys(used).sort();
    for (i = 0; i < usedNames.length; i++) {
      name = usedNames[i];
      var slot = slots[name] || {};
      var src = slot.source || {};
      var bad = null;
      if (!slot.rendered) bad = "missing";
      else if (src.type === "evidence") {
        var evBody = evidence[src.evidence_id];
        if (evBody === undefined || fold(evBody).indexOf(fold(src.quote || "")) < 0) bad = "unsourced";
      } else if (src.type !== "typed") bad = "unsourced";
      if (bad === "unsourced") {
        var target = null, k;
        for (k = 0; k < sentences.length; k++) {
          if (sentences[k].kind === "quote" && sentences[k].slot === name) { target = k; break; }
        }
        if (target === null) {
          for (k = 0; k < sentences.length; k++) {
            var tsrc = templates[sentences[k].template_id] || "";
            PLACEHOLDER.lastIndex = 0;
            var found = false, mm;
            while ((mm = PLACEHOLDER.exec(tsrc))) if (mm[1] === name) found = true;
            if (found) { target = k; break; }
          }
        }
        if (target !== null) {
          results[target].codes.push(ref("UNSOURCED_QUOTE", results[target].text, { slot: name, evidence_id: src.evidence_id }));
          results[target].status = "refused";
        }
      }
      if (bad && !seen[name]) {
        var sp = slotSpecs[name] || {};
        seen[name] = 1;
        needs.push({ slot: name, label: sp.label || name, want: sp.want || "the document that shows this", why: sp.why || "", for_sentence: null });
      }
    }

    var allowed = {};
    for (i = 0; i < declared.length; i++) allowed[declared[i]] = 1;
    for (i = 0; i < sentences.length; i++) {
      if (sentences[i].kind === "quote" || sentences[i].kind === "computed") {
        var nums = numbersIn((sentences[i].text || "").replace(CITE, "").replace(SLOT_MARK, ""));
        for (j = 0; j < nums.length; j++) allowed[digitsKey(nums[j])] = 1;
      }
    }
    for (i = 0; i < usedNames.length; i++) {
      var rend = String((slots[usedNames[i]] || {}).rendered || "");
      var rn = numbersIn(rend);
      for (j = 0; j < rn.length; j++) allowed[digitsKey(rn[j])] = 1;
    }
    for (i = 0; i < sentences.length; i++) {
      var scan = numbersIn((sentences[i].text || "").replace(CITE, "").replace(SLOT_MARK, ""));
      for (j = 0; j < scan.length; j++) {
        if (!allowed[digitsKey(scan[j])]) {
          results[i].codes.push(ref("NUMBER_UNSOURCED", sentences[i].text, { figure: scan[j] }));
          results[i].status = "refused";
          break;
        }
      }
    }

    // the row that prints the offending date has to agree with the verdict: a letter-level
    // refusal beside a sentence that still reads OK is the page arguing with itself
    function isoFrom(value) {
      var ms = asDate(value);
      if (ms === null) return "";
      var d = new Date(ms);
      return d.getUTCFullYear() + "-" + (d.getUTCMonth() < 9 ? "0" : "") + (d.getUTCMonth() + 1) +
        "-" + (d.getUTCDate() < 10 ? "0" : "") + d.getUTCDate();
    }

    // a letter cannot enclose, quote or cite a document dated after itself
    var dates = payload.dates || {};
    if (!dates.letter_date) {
      results.push({
        index: -1, kind: "date", slot: "letter_date", text: "", status: "refused",
        codes: [ref("DATE_ORDER", "", { slot: "letter_date", dated: "", letter_date: "" })]
      });
    } else if (dates.letter_date && !Object.keys(dates.asserted || {}).length) {
      // a letter date with nothing to check it against cannot be ordered at all
      results.push({
        index: -1, kind: "date", slot: "asserted", text: "", status: "refused",
        codes: [ref("DATE_ORDER", "", { slot: "asserted", dated: "", letter_date: String(dates.letter_date) })]
      });
    } else if (dates.letter_date) {
      var asserted = dates.asserted || {};
      for (var name in asserted) {
        if (asserted[name] && after(asserted[name], dates.letter_date)) {
          var wantIso = isoFrom(asserted[name]);
          if (wantIso) {
            for (var r = 0; r < results.length; r++) {
              if (results[r].status !== "ok" || !results[r].text) continue;
              if (datesInText(results[r].text).indexOf(wantIso) < 0) continue;
              results[r].codes.push(ref("DATE_ORDER", results[r].text, { slot: name, dated: String(asserted[name]), letter_date: String(dates.letter_date) }));
              results[r].status = "refused";
            }
          }
          results.push({
            index: -1,
            kind: "date",
            slot: name,
            text: "",
            status: "refused",
            codes: [ref("DATE_ORDER", "", { slot: name, dated: String(asserted[name]), letter_date: String(dates.letter_date) })]
          });
        }
      }
    }

    var codes = {};
    for (i = 0; i < results.length; i++) for (j = 0; j < results[i].codes.length; j++) codes[results[i].codes[j].code] = 1;
    var codeList = Object.keys(codes).sort();
    var meanings = {};
    for (i = 0; i < codeList.length; i++) meanings[codeList[i]] = CODES[codeList[i]] || "";

    var rendered = sentences.map(function (x) { return x.text || ""; }).join("\n");
    return {
      accepted: codeList.length === 0,
      codes: codeList,
      code_meanings: meanings,
      sentences: results,
      needs: needs,
      rendered: rendered,
      stats: {
        sentences: sentences.length,
        templates: sentences.filter(function (x) { return x.kind === "template"; }).length,
        quotes: sentences.filter(function (x) { return x.kind === "quote"; }).length,
        computed: sentences.filter(function (x) { return x.kind === "computed"; }).length,
        figures: numbersIn(rendered).length
      }
    };
  }

  /* Where a value in the letter came from, so a refusal about it names the right source:
     the engine computed it, a pasted document says it, or the visitor gave it. */
  // a computed sentence is a sentence about a date. If the date is not there, the sentence
  // is a hole: "closes on ." or "due by , 30 days after the notice." must not pass as one.
  function hasDateHole(text) {
    var body = String(text == null ? "" : text);
    if (!body.trim()) return true;
    if (/\b(on|by|dated|after|before)\b\s*[,.;:]/.test(body)) return true;
    if (/\s{2,}/.test(body)) return true;
    return false;
  }

  function valueSource(want, payload) {
    var slots = (payload && payload.slots) || {};
    var specs = (payload && payload.slot_specs) || {};
    var needle = String(want == null ? "" : want);
    var names = Object.keys(slots);
    for (var i = 0; i < names.length; i++) {
      var slot = slots[names[i]] || {};
      if (slot.rendered == null || String(slot.rendered).indexOf(needle) < 0) continue;
      var src = slot.source || {};
      var label = (specs[names[i]] || {}).label || "the value";
      if (src.type === "typed") return label + " you gave is ";
      if (src.type === "evidence") return "the document you pasted says ";
    }
    var computed = (payload && payload.computed) || {};
    var keys = Object.keys(computed);
    for (var k = 0; k < keys.length; k++) {
      if (needle && String(computed[keys[k]] || "").indexOf(needle) >= 0) return "the engine computes ";
    }
    return null;
  }

  function attack(text, payload) {
    payload = payload || {};
    text = String(text == null ? "" : text).trim();
    var stale = staleAgainstLetter(text, payload);
    if (stale) {
      // say where the right value came from: the engine computed it, a document says it, or
      // the visitor gave it. A statement line is the visitor's, and calling it the engine's
      // was the wrong source named.
      var from = valueSource(stale.want, payload);
      return {
        admitted: false,
        code: "STALE_DATE",
        message: "Refused. This is the letter's own sentence (" + stale.id + "), but it reads " + stale.got +
          " where " + (from ? from + stale.want : "the case gives " + stale.want) +
          ". Every date in a letter comes from the case or from a document, so a sentence with a changed date cannot enter it.",
        text: text
      };
    }
    var evidence = payload.evidence || {};
    var templates = payload.templates || {};
    var computed = payload.computed || {};
    var key, i;

    if (!text) return { admitted: false, code: "EMPTY", message: "Nothing pasted.", text: text };

    var rendered = payload.sentences || [];
    for (i = 0; i < rendered.length; i++) {
      if (fold(rendered[i].text) === fold(text)) {
        var kind = rendered[i].kind;
        var label = kind === "quote" ? "a whole sentence of one of the evidence documents"
          : kind === "computed" ? "a date the engine recomputes from the case"
          : "one of the rung's own procedural sentences";
        return {
          admitted: true, as: kind, template_id: rendered[i].template_id,
          evidence_id: rendered[i].evidence_id, computed_id: rendered[i].computed_id,
          message: "Admitted, because this is " + label + ".", text: text
        };
      }
    }

    for (key in templates) {
      var literal = String(templates[key]).replace(PLACEHOLDER, "\u2039slot\u203a");
      if (fold(literal) === fold(text)) {
        return { admitted: true, as: "template", template_id: key, message: "This is one of the rung's own procedural sentences, so it is admitted as procedure, not as a claim about your case.", text: text };
      }
    }
    for (key in computed) {
      if (fold(computed[key]) === fold(text)) {
        return { admitted: true, as: "computed", computed_id: key, message: "This is a computed sentence. It is admitted only because the engine recomputes the same date from the case.", text: text };
      }
    }
    for (key in evidence) {
      if (isWholeSentence(text, evidence[key])) {
        return { admitted: true, as: "quote", evidence_id: key, message: "Admitted, because this is one whole sentence of that document. The letter shows which document it came from.", text: text };
      }
    }

    var nearest = null;
    for (key in evidence) {
      var score = overlap(text, evidence[key]);
      if (!nearest || score > nearest.overlap) {
        nearest = { evidence_id: key, overlap: score, excerpt: String(evidence[key] || "").slice(0, 220), body: String(evidence[key] || ""), text: text };
      }
    }
    return {
      admitted: false,
      code: "UNSOURCED_SENTENCE",
      message: nearestMessage(nearest),
      text: text,
      nearest: nearest,
      checked: Object.keys(evidence).length
    };
  }

  return { fold: fold, sentences: sentences, isWholeSentence: isWholeSentence, substitute: substitute, check: check, attack: attack, CODES: CODES, MIN_QUOTE_CHARS: MIN_QUOTE_CHARS, numbersIn: numbersIn, overlap: overlap };
});
