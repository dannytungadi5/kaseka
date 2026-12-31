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

  var MONEY = /(?<![\d.])(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})(?![\d])/g;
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

  K.parseStatementLine = function (line) {
    var text = norm(line);
    var out = { line: text, amount: null, mmdd: null, descriptor: null };
    var match = MMDD.exec(text);
    if (match) out.mmdd = (match[1].length === 1 ? "0" + match[1] : match[1]) + "/" +
      (match[2].length === 1 ? "0" + match[2] : match[2]);
    var amounts = text.match(MONEY);
    if (amounts && amounts.length) out.amount = amounts[amounts.length - 1];
    var rest = out.mmdd ? text.slice(out.mmdd.length).trim() : text;
    // a statement line reads MERCHANT [CITY] STORE# ... : the merchant is what sits before
    // the store marker, and the token right after it is the city, not part of the name
    var store = /#\S+/.exec(rest);
    if (store) {
      // the name is what precedes the store marker; the city, the state and the product
      // words that follow it are not part of the merchant
      rest = rest.slice(0, store.index);
    }
    rest = rest.replace(MONEY, "").replace(/#\S+/g, "").replace(/\b[A-Z]{2}\b/g, "");
    var tokens = rest.split(/\s+/).filter(function (t) { return t; });
    out.descriptor = tokens.slice(0, 4).join(" ").trim();
    return out;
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
      dates: { letter_date: noticeDate, asserted: { merchant_reply: input && input.merchantDate ? input.merchantDate : noticeDate } }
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
