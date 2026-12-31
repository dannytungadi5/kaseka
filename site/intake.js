/* The visitor's own case, built in the browser.

   Everything here runs on the two strings the visitor pastes: no request, no model,
   no upload, and nothing is written anywhere. It builds the same notice skeleton the
   engine builds for the worked sample, from the same rung plan, the same templates and
   the same date arithmetic, and hands it to the same gate. Whatever the visitor has
   not supplied stays unsourced, so the gate refuses it and names the slot, which is
   the point: a stranger can watch their own words get refused.

   The date arithmetic and the statement-line parser mirror kaseka/rail.py and
   kaseka/intake.py; scripts/parity_intake.py proves the two agree. */
(function (root) {
  var K = {};

  // no lookbehind anywhere in this file: older Safari either rejects the syntax outright or
  // silently never matches, and a file that does not parse leaves window.KasekaIntake
  // undefined, which turns the box into a button that does nothing and says nothing. The
  // digit before a match is checked by hand instead.
  var MONEY = /(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})(?![\d])/g;
  var MMDD = /^(\d{2})\/(\d{2})\b/;
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December"];

  function norm(value) {
    return String(value == null ? "" : value).replace(/\s+/g, " ").trim();
  }

  function isoDate(d) {
    var m = d.getUTCMonth() + 1, day = d.getUTCDate();
    return d.getUTCFullYear() + "-" + (m < 10 ? "0" : "") + m + "-" + (day < 10 ? "0" : "") + day;
  }

  function parseISO(value) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ""));
    if (!m) return null;
    return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
  }

  function addDays(value, days) {
    var d = parseISO(value);
    if (!d) return null;
    d.setUTCDate(d.getUTCDate() + days);
    return isoDate(d);
  }

  function longDate(value) {
    var d = parseISO(value);
    if (!d) return "";
    return d.getUTCDate() + " " + MONTHS[d.getUTCMonth()] + " " + d.getUTCFullYear();
  }

  // a figure only counts when no digit or decimal point sits in front of it: the same test
  // the lookbehind used to make, written without it
  function moneyIn(text) {
    var body = String(text == null ? "" : text);
    var out = [], m;
    MONEY.lastIndex = 0;
    while ((m = MONEY.exec(body))) {
      var before = body.charAt(m.index - 1);
      if (/\d/.test(before) || before === ".") continue;
      out.push(m[0]);
    }
    return out;
  }

  function stripMoney(text) {
    var body = String(text == null ? "" : text);
    var out = "", last = 0, m;
    MONEY.lastIndex = 0;
    while ((m = MONEY.exec(body))) {
      var before = body.charAt(m.index - 1);
      if (/\d/.test(before) || before === ".") continue;
      out += body.slice(last, m.index);
      last = m.index + m[0].length;
    }
    return out + body.slice(last);
  }

  // a statement line is printed in capitals; a name in a letter is not shouted
  function titleCase(name) {
    return String(name || "").split(/\s+/).filter(Boolean).map(function (word) {
      if (/[0-9&']/.test(word)) return word;              // 7-ELEVEN, AT&T: as printed
      if (word.length <= 2) return word.toUpperCase();    // an initialism, not a name
      return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();
    }).join(" ");
  }

  K.parseStatementLine = function (line) {
    var text = norm(line);
    var out = { line: text, amount: null, mmdd: null, descriptor: null };
    var match = MMDD.exec(text);
    if (match) out.mmdd = (match[1].length === 1 ? "0" + match[1] : match[1]) + "/" +
      (match[2].length === 1 ? "0" + match[2] : match[2]);
    var amounts = moneyIn(text);
    if (amounts.length) out.amount = amounts[amounts.length - 1];
    var rest = out.mmdd ? text.slice(out.mmdd.length).trim() : text;
    // a statement line reads MERCHANT [CITY] STORE# ... : the merchant is what sits before
    // the store marker, and the token right after it is the city, not part of the name
    var store = /#\S+/.exec(rest);
    if (store) {
      // the name is what precedes the store marker; the city, the state and the product
      // words that follow it are not part of the merchant
      rest = rest.slice(0, store.index);
    }
    rest = stripMoney(rest).replace(/#\S+/g, "").replace(/\b[A-Z]{2}\b/g, "");
    var tokens = rest.split(/\s+/).filter(function (t) { return t; });
    // nothing merchant-shaped in the line means no merchant: a guess in a statement slot is
    // worse than an empty one, because the gate would print it as though the line said it.
    // A statement line carries a transaction date, an amount and a store marker; a paste
    // with fewer than two of the three is not a statement line, and a name taken off it
    // would be a guess printed in a statement slot.
    var signals = (out.mmdd ? 1 : 0) + (out.amount ? 1 : 0) + (store ? 1 : 0);
    var named = tokens.filter(function (t) { return /[A-Za-z]{2,}/.test(t); });
    var letters = named.join(" ").replace(/[^A-Za-z]/g, "");
    if (signals >= 2 && letters.length >= 4) out.descriptor = titleCase(named.slice(0, 4).join(" "));
    return out;
  };

  function isoOf(year, month, day) {
    if (!year || !month || !day || month > 12 || day > 31) return null;
    return year + "-" + (month < 10 ? "0" : "") + month + "-" + (day < 10 ? "0" : "") + day;
  }

  function monthNumber(word) {
    var w = String(word || "").toLowerCase().replace(/\.$/, "");
    for (var i = 0; i < MONTHS.length; i++) {
      if (MONTHS[i].toLowerCase().indexOf(w) === 0) return i + 1;
    }
    return 0;
  }

  // The reply's own date, read only when the refusal dates itself: "dated 3 March 2026",
  // "signed for on 3 March 2026", "3/3/2026". A date that the sentence does not attach to
  // the reply is left alone rather than guessed at, and the slot stays empty.
  var CUE = /\b(dated|date of|signed(?:\s+for)?(?:\s+on)?|replied(?:\s+on)?|reply\s+dated|letter\s+dated|response\s+dated)\b/i;
  K.replyDate = function (message) {
    var text = norm(message);
    var cue = CUE.exec(text);
    if (!cue) return null;
    var tail = text.slice(cue.index + cue[0].length, cue.index + cue[0].length + 40);
    var m = /(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})/.exec(tail);
    if (m) return isoOf(+m[3], monthNumber(m[2]), +m[1]);
    m = /([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})/.exec(tail);
    if (m) return isoOf(+m[3], monthNumber(m[1]), +m[2]);
    m = /(\d{4})-(\d{2})-(\d{2})/.exec(tail);
    if (m) return isoOf(+m[1], +m[2], +m[3]);
    m = /(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(tail);
    if (m) return isoOf(+m[3], +m[1], +m[2]);
    return null;
  };

  // statement_date, notice date, and the three deadlines the notice letter prints
  K.deadlines = function (statementDate, noticeDate, cycleDays) {
    var cycle = Math.max(1, Math.min(31, parseInt(cycleDays, 10) || 31));
    var windowCloses = addDays(statementDate, 60);
    var ackBy = addDays(noticeDate, 30);
    var twoCycles = addDays(noticeDate, cycle * 2);
    var cap = addDays(noticeDate, 90);
    var resolveBy = (parseISO(twoCycles) <= parseISO(cap)) ? twoCycles : cap;
    var daysToNotice = Math.round((parseISO(noticeDate) - parseISO(statementDate)) / 86400000);
    return {
      notice_date: noticeDate,
      window_closes: windowCloses,
      ack_by: ackBy,
      resolve_by: resolveBy,
      resolve_cap: cap,
      two_cycles: twoCycles,
      billing_cycle_days: cycle,
      days_to_notice: daysToNotice
    };
  };

  K.renderComputed = function (spec, deadlines) {
    var value = deadlines[spec.deadline];
    var rendered = spec.raw ? String(value) : longDate(value);
    var template = spec.template;
    if (template.indexOf("{{count_word}}") !== -1) {
      template = template.replace("{{count_word}}", value === 1 ? "day" : "days");
    }
    return template.replace("{{date}}", rendered);
  };
  var renderComputed = K.renderComputed;

  /* build(input, data)
     input: { statementLine, merchantMessage, noticeDate, cycleDays }
     data:  the page's D object, which carries own_case, gate.templates and gate.slots */
  K.build = function (input, data) {
    var gate = root.KasekaGate;
    var own = (data && data.own_case) || {};
    var templates = (data && data.gate && data.gate.templates) || {};
    var sampleSlots = (data && data.gate && data.gate.slots) || {};
    var parsed = K.parseStatementLine(input && input.statementLine);
    var message = norm(input && input.merchantMessage);
    var statementDate = input && input.statementDate ? input.statementDate : null;
    var noticeDate = (input && input.noticeDate) || isoDate(new Date());
    var deadlines = K.deadlines(statementDate, noticeDate, input && input.cycleDays);
    // the reply's date comes out of the reply itself when the reply dates itself
    var replyDate = (input && input.merchantDate) || K.replyDate(message) || null;

    var evidence = {};
    var slots = {};
    Object.keys(sampleSlots).forEach(function (name) {
      slots[name] = { rendered: null, source: { type: "none" } };
    });
    // optional fields, if the page ever asks for them: they are typed values, exactly as
    // they would be in the product, and nothing here guesses them
    var fields = (input && input.fields) || {};
    Object.keys(fields).forEach(function (name) {
      var value = fields[name];
      if (!value) return;
      var shown = /_date$/.test(name) && /^\d{4}-\d{2}-\d{2}$/.test(value) ? longDate(value) : String(value);
      slots[name] = { rendered: shown, source: { type: "typed", field: name } };
    });

    if (parsed.amount) {
      slots.amount = { rendered: "$" + parsed.amount, source: { type: "typed", field: "amount" } };
    }
    if (parsed.descriptor && !(slots.merchant_name && slots.merchant_name.rendered)) {
      slots.merchant_name = { rendered: parsed.descriptor, source: { type: "typed", field: "merchant_name" } };
    }
    if (statementDate) {
      slots.statement_date = { rendered: longDate(statementDate), source: { type: "typed", field: "statement_date" } };
    }
    if (message) {
      evidence["ev-001"] = message;
      slots.merchant_refusal = { rendered: message, source: { type: "evidence", evidence_id: "ev-001" } };
    }
    if (replyDate) {
      slots.merchant_message_date = { rendered: longDate(replyDate), source: { type: "typed", field: "merchant_message_date" } };
    }

    var computed = {};
    Object.keys(own.computed || {}).forEach(function (id) {
      computed[id] = renderComputed(own.computed[id], deadlines);
    });

    var sentences = [];
    (own.plan || []).forEach(function (step) {
      if (step.kind === "template") {
        var source = templates[step.template_id];
        if (!source) return;
        sentences.push({ kind: "template", template_id: step.template_id, text: gate.substitute(source, slots).rendered });
      } else if (step.kind === "quote") {
        var slot = slots[step.slot] || {};
        sentences.push({
          kind: "quote",
          slot: step.slot,
          evidence_id: (slot.source || {}).evidence_id || null,
          text: slot.rendered || "\u2039" + step.slot + "\u203a"
        });
      } else {
        sentences.push({ kind: "computed", computed_id: step.computed_id, text: computed[step.computed_id] || "" });
      }
    });

    var payload = {
      rung: "01-notice",
      sentences: sentences,
      slots: slots,
      evidence: evidence,
      templates: templates,
      computed: computed,
      declared_numbers: own.declared_numbers || [],
      slot_specs: own.slot_specs || {},
      dates: (function () {
        // every date the letter prints is declared here so the gate can order them: the
        // statement's date and the reply's date are in the letter, so they are asserted
        var asserted = {};
        if (statementDate) asserted.statement_date = statementDate;
        if (replyDate) asserted.merchant_message_date = replyDate;
        asserted.notice_sent = noticeDate;
        return { letter_date: noticeDate, asserted: asserted };
      })()
    };

    var verdict = gate.check(payload);
    var missing = [];
    Object.keys(slots).forEach(function (name) {
      if (!slots[name].rendered && (own.slot_specs || {})[name]) {
        var spec = own.slot_specs[name] || {};
        missing.push({ slot: name, label: spec.label || name, want: spec.want || "the document that shows this" });
      }
    });
    return { payload: payload, verdict: verdict, parsed: parsed, deadlines: deadlines, missing: missing };
  };

  root.KasekaIntake = K;
})(typeof window !== "undefined" ? window : globalThis);
