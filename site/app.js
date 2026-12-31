/* The judge page. No framework, no build step, no network.
 * Everything it draws comes from data.js, which the engine wrote on this run.
 */
(function () {
  var D = window.KASEKA;
  var G = window.KasekaGate;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (id) { return document.getElementById(id); };

  var counterCells = [];
  var countersDone = false;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function bytes(n) {
    if (n === null || n === undefined) return "";
    return n < 1024 ? n + " B" : (n / 1024).toFixed(1) + " KB";
  }

  // "2026-12-30T20:54:32-08:00" -> "30 Dec, 20:54", the way Box reports it
  function stamp(iso, withZone) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    var hh = String(d.getHours()), mm = String(d.getMinutes());
    if (hh.length < 2) hh = "0" + hh;
    if (mm.length < 2) mm = "0" + mm;
    var out = d.getDate() + " " + months[d.getMonth()] + ", " + hh + ":" + mm;
    if (withZone) {
      var zone = "";
      try {
        zone = (new Intl.DateTimeFormat("en", { timeZoneName: "short" }).formatToParts(d)
          .filter(function (part) { return part.type === "timeZoneName"; })[0] || {}).value || "";
      } catch (error) { zone = ""; }
      out += " " + (zone || "local");
    }
    return out;
  }

  function boxItems() {
    var box = D.box_folder || {};
    return (box.read && box.items && box.items.length) ? box.items : null;
  }

  function mmss(seconds) {
    var m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
    return "+" + m + ":" + (s < 10 ? "0" : "") + s;
  }

  /* ---------- status line ----------
     The one-line status lives in the footer note and in the band copy now; the
     chip itself is gone from the layout, so nothing here writes to it. */

  /* ---------- the ladder ---------- */
  var ladderRows = [];

  function renderLadder() {
    var host = $("ladder");
    host.textContent = "";
    ladderRows = [];
    D.ladder.forEach(function (rung, index) {
      var row = el("div", "rung pre");
      row.style.setProperty("--i", index);

      var date = el("div", "rung-date");
      date.appendChild(el("span", "real", rung.due_label));
      date.appendChild(el("span", "demo", "demo " + rung.demo_at));

      var body = el("div", "rung-body");
      body.appendChild(el("h3", null, rung.name));
      var cite = el("span", "cite" + (rung.kind === "legal" ? " legal" : ""), rung.citation);
      body.appendChild(cite);

      // the demo starts from nothing filed and files each rung as the clock reaches it
      var pill = el("span", "pill upcoming", "upcoming");
      var doc = el("span", "doc");
      doc.appendChild(el("span", "doc-sep", "filed as "));
      doc.appendChild(el("span", "doc-name", rung.document || ""));
      body.appendChild(doc);
      row.appendChild(date);
      row.appendChild(body);
      row.appendChild(pill);
      host.appendChild(row);
      ladderRows.push({ row: row, pill: pill, rung: rung, doc: body.querySelector(".doc") });
    });
  }
  renderLadder();
  function settle() {
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () {
        Array.prototype.forEach.call(document.querySelectorAll(".pre"), function (node) {
          node.classList.remove("pre");
        });
      });
    });
  }
  settle();

  /* ---------- the demo clock ---------- */
  // one demo minute per rung, played fast: about a second and a half of real time
  // per rung, so a visitor sees the ladder move. The real dates beside it are the
  // regulation's and the note under the control says so.
  var clock = { running: false, started: false, elapsed: 0, last: 0, per: D.demo_clock.seconds_per_rung, rate: 40 };

  function paintClock() {
    var reached = Math.floor(clock.elapsed / clock.per);
    var filed = 0;
    $("demo-clock").innerHTML = "demo <b>" + mmss(clock.elapsed) + "</b>";
    ladderRows.forEach(function (item, index) {
      var status = !clock.started ? "upcoming"
        : reached > index ? "filed" : (reached === index ? "due" : "upcoming");
      if (status === "filed") filed += 1;
      item.row.classList.toggle("is-live", reached >= index);
      if (item.pill.textContent !== status) {
        item.pill.textContent = status;
        item.pill.className = "pill " + status;
      }
      if (item.doc) item.doc.hidden = status !== "filed";
    });
    $("clock-state").textContent = !clock.started
      ? "replay at day 0: the clock has not run, so this panel shows the case before any rung fired. The folder below is the finished case."
      : filed === 0
        ? "clock running, nothing filed yet"
        : filed + " of " + ladderRows.length + " rungs filed, in order";
  }

  function tick(ts) {
    if (!clock.running) return;
    if (!clock.last) clock.last = ts;
    clock.elapsed += ((ts - clock.last) / 1000) * clock.rate;
    clock.last = ts;
    paintClock();
    if (Math.floor(clock.elapsed / clock.per) >= D.ladder_day0.length) {
      clock.running = false;
      $("clock-run").textContent = "Run the demo clock";
      return;
    }
    window.requestAnimationFrame(tick);
  }

  $("clock-run").addEventListener("click", function () {
    if (clock.running) {
      clock.running = false;
      this.textContent = "Run the demo clock";
      return;
    }
    if (Math.floor(clock.elapsed / clock.per) >= D.ladder_day0.length) {
      clock.elapsed = 0;
      clock.started = false;
      paintClock();
    }
    clock.started = true;
    clock.running = true;
    clock.last = 0;
    this.textContent = "Pause";
    window.requestAnimationFrame(tick);
  });

  $("clock-step").addEventListener("click", function () {
    clock.running = false;
    $("clock-run").textContent = "Run the demo clock";
    clock.started = true;
    clock.elapsed = Math.min((Math.floor(clock.elapsed / clock.per) + 1) * clock.per, clock.per * D.ladder_day0.length);
    paintClock();
  });

  paintClock();

  /* ---------- the folder card in the hero ---------- */
  (function () {
    var list = $("fc-list");
    var shown = 0;
    var fromBox = boxItems();
    var rows = fromBox ? fromBox.filter(function (i) { return i.type !== "folder"; })
                       : D.folder.filter(function (i) { return !i.dir; });
    rows.forEach(function (item) {
      if (shown >= 6) return;
      var li = el("li");
      var name = el("span", "fname" + (item.name === "00-case.json" ? " dim" : ""), item.name);
      li.appendChild(name);
      li.appendChild(el("span", "fsize", bytes(item.size || item.bytes)));
      list.appendChild(li);
      shown += 1;
    });
    $("fc-case").textContent = D.case.case_id;
    var box = D.box_folder || {};
    $("fc-count").textContent = rows.length + " files, read " + stamp(box.listed_at, true);
  })();

  /* ---------- the metrics and the band, from the case file ---------- */
  (function () {
    var host = $("metrics");
    if (host) {
      [
        { v: D.evidence_panel.model.calls, cap: "sentences written by a model" },
        { v: D.ladder.length, cap: "dated rungs, three of them the regulation's" },
        { v: D.documents.length, cap: "documents filed: four rungs and the close" }
      ].forEach(function (item) {
        var cell = el("div", "metric");
        cell.appendChild(el("b", null, String(item.v)));
        cell.appendChild(document.createTextNode(item.cap));
        host.appendChild(cell);
      });
    }
    var band = $("rungs");
    if (band) {
      D.ladder.forEach(function (rung, index) {
        var cell = el("div", "r" + (index === 0 ? " live" : ""));
        cell.appendChild(el("div", "k", "Rung 0" + rung.seq));
        cell.appendChild(el("div", "t", rung.name));
        cell.appendChild(el("div", "cite", rung.citation));
        cell.appendChild(el("div", "date", rung.due_label));
        band.appendChild(cell);
      });
    }
  })();

  /* ---------- a CTA takes the keyboard with it ---------- */
  Array.prototype.forEach.call(document.querySelectorAll('.cta[href="#gate"]'), function (link) {
    link.addEventListener("click", function () {
      window.setTimeout(function () {
        if (input) input.focus({ preventScroll: true });
      }, 120);
    });
  });

  /* ---------- the attack box ---------- */
  var input = $("attack-input");
  var result = $("attack-result");

  function renderVerdict(verdict) {
    result.textContent = "";
    result.classList.add("show");

    var line = el("div", "verdict-line");
    line.appendChild(el("span", "badge " + (verdict.admitted ? "admitted" : "refused"), verdict.admitted ? "admitted" : "refused"));
    var code = verdict.code || verdict.as || "";
    line.appendChild(el("code", null, code));
    result.appendChild(line);

    var message = el("p", null, verdict.message);
    result.appendChild(message);

    var meta = el("div", "attack-meta");
    if (verdict.admitted) {
      if (verdict.evidence_id) {
        var ev = (D.evidence || []).filter(function (e) { return e.id === verdict.evidence_id; })[0];
        meta.appendChild(el("span", null, "source: " + verdict.evidence_id + (ev ? " · " + ev.label : "")));
      } else if (verdict.template_id) {
        meta.appendChild(el("span", null, "template: " + verdict.template_id));
      } else if (verdict.computed_id) {
        meta.appendChild(el("span", null, "computed: " + verdict.computed_id));
      }
    } else if (verdict.checked !== undefined) {
      meta.appendChild(el("span", null, "checked against " + verdict.checked + " evidence items"));
    }
    result.appendChild(meta);

    if (verdict.nearest) {
      var near = el("div", "nearest");
      near.appendChild(el("div", null, "closest evidence: " + verdict.nearest.evidence_id + " · word overlap " + verdict.nearest.overlap));
      near.appendChild(el("div", null, '"' + verdict.nearest.excerpt + '"'));
      result.appendChild(near);
    }
  }

  var presets = $("attack-presets");
  // the one criterion a judge cannot otherwise see: a letter that cites a document
  // dated after itself is refused, and this button proves it on the real case
  (function () {
    var button = el("button", "chip", "an impossible date order refused");
    button.type = "button";
    button.title = "runs the whole gate over the sample letter dated 3 September 2026, which encloses the merchant's reply of 19 September 2026";
    button.addEventListener("click", function () {
      var payload = JSON.parse(JSON.stringify(D.gate));
      payload.dates = { letter_date: "2026-09-03", asserted: { statement_date: "2026-09-02", merchant_message_date: "2026-09-19" } };
      var count = (payload.sentences || []).length;
      var verdict = G.check(payload);
      result.textContent = "";
      result.classList.add("show");
      var line = el("div", "verdict-line");
      line.appendChild(el("span", "badge " + (verdict.accepted ? "admitted" : "refused"), verdict.accepted ? "admitted" : "refused"));
      line.appendChild(el("code", null, verdict.codes.join(", ")));
      result.appendChild(line);
      result.appendChild(el("p", null,
        "This is the letter in the panel above, backdated to 3 September 2026 while it still encloses the merchant's reply of 19 September 2026, so it cites a document that did not exist when it was written. DATE_ORDER refuses it. The same letter with its real date, 21 September 2026, is accepted."));
      var meta = el("div", "attack-meta");
      meta.appendChild(el("span", null, "checked against the whole letter, " + count + " sentences, the same letter the panel shows"));
      result.appendChild(meta);
    });
    presets.appendChild(button);
  })();

  D.attacks.forEach(function (attack) {
    var chip = el("button", "chip");
    chip.type = "button";
    chip.title = attack.text;
    var tag = attack.verdict.admitted ? "admitted" : "refused";
    chip.appendChild(document.createTextNode(attack.label));
    chip.appendChild(el("span", "tag", "  " + tag));
    chip.addEventListener("click", function () {
      input.value = attack.text;
      renderVerdict(G.attack(attack.text, D.gate));
    });
    presets.appendChild(chip);
  });

  $("attack-run").addEventListener("click", function () {
    renderVerdict(G.attack(input.value, D.gate));
  });
  input.addEventListener("keydown", function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      renderVerdict(G.attack(input.value, D.gate));
    }
  });
  input.value = D.attacks[0].text;
  renderVerdict(G.attack(input.value, D.gate));

  /* ---------- the refusal beat ---------- */
  var letterBody = $("letter-body");
  var rail = $("evidence-rail");
  var beatStatus = $("beat-status");
  var timers = [];

  function clearTimers() {
    timers.forEach(function (t) { window.clearTimeout(t); });
    timers = [];
  }
  function later(fn, ms) { timers.push(window.setTimeout(fn, ms)); }

  // The hero panel shows the first twelve sentences: the letterhead, the purpose,
  // the amount line that carries the strike, and the merchant's quoted reply. The
  // rest is one click away, so the hero stays scannable and the letter stays whole.
  var LETTER_CUT = 12;
  var letterExpanded = false;

  // a value the user typed is used as typed and never shown as if a document said it,
  // so a line that carries one is marked typed, the same weight as computed
  // A typed value is marked where a reader would otherwise doubt it: the statement date
  // and the merchant's name, the two typed facts the letter turns on. Tagging every line
  // that happens to contain a typed value put ten tags on the page, which is noise.
  var TYPED_SLOTS = ["statement_date", "merchant_name"];
  var TYPED_TEMPLATES = {};
  (function () {
    var templates = (D.gate && D.gate.templates) || {};
    Object.keys(templates).forEach(function (id) {
      var source = String(templates[id] || "");
      TYPED_SLOTS.forEach(function (slot) {
        if (source.indexOf("{{" + slot + "}}") !== -1) TYPED_TEMPLATES[id] = true;
      });
    });
  })();
  function typedIn(templateId) {
    return !!(templateId && TYPED_TEMPLATES[templateId]);
  }

  function renderLetterInto(body, state, mode, cap) {
    body.textContent = "";
    var refusedIndices = {};
    state.sentences.forEach(function (s) {
      if (s.status === "refused") refusedIndices[s.index] = true;
    });
    // the refused line prints the value the user typed; what is missing is the document
    // behind it, so the sentence is shown whole and struck rather than shown with a hole
    var accepted = {};
    ((D.letter && D.letter.after && D.letter.after.sentences) || []).forEach(function (s) {
      if (s.template_id) accepted[s.template_id] = s.text;
    });
    state.sentences.forEach(function (sentence) {
      var refused = refusedIndices[sentence.index];
      var line = el("div", "line");
      var shown = sentence.text;
      if (mode !== "after" && shown.indexOf("\u2039") !== -1 && sentence.template_id && accepted[sentence.template_id]) {
        shown = accepted[sentence.template_id];
      }
      var text = el("span", "line-text", shown);
      if (sentence.template_id) line.setAttribute("data-template", sentence.template_id);
      line.appendChild(text);
      if (sentence.kind === "quote" && sentence.evidence_id) {
        line.appendChild(el("span", "src", sentence.evidence_id));
      } else if (sentence.kind === "computed") {
        line.appendChild(el("span", "src", "computed"));
      } else if (typedIn(sentence.template_id)) {
        line.appendChild(el("span", "src", "you typed this"));
      }
      if (mode === "after" && refused) {
        line.classList.add("ok");
        var mark = el("span", "src", " sourced");
        line.appendChild(mark);
      } else if (refused) {
        line.classList.add("struck");
      }
      body.appendChild(line);
    });
    if (cap) {
      var lines = Array.prototype.slice.call(body.children);
      lines.forEach(function (node, index) {
        if (index >= LETTER_CUT) node.classList.add("beyond");
      });
      var more = $("letter-more");
      if (more) {
        more.hidden = lines.length <= LETTER_CUT;
        more.textContent = letterExpanded
          ? "collapse the letter"
          : "read the whole letter (" + state.stats.sentences + " sentences)";
        body.classList.toggle("capped", !letterExpanded && lines.length > LETTER_CUT);
      }
    }
  }

  function renderLetter(state, mode) {
    renderLetterInto(letterBody, state, mode, true);
    $("letter-state").textContent = state.accepted ? "accepted" : "refused";
    $("letter-stats").textContent =
      state.stats.sentences + " sentences · " + state.stats.templates + " template · " +
      state.stats.quotes + " quote · " + state.stats.computed + " computed · " + state.stats.figures + " figures";
    $("letter-codes").textContent = state.codes.length ? state.codes.join(", ") : "every sentence sourced";
  }

  function renderSecondLetter() {
    var card = el("div", "letter");
    card.style.marginTop = "18px";
    var head = el("div", "lhead");
    head.appendChild(el("span", null, "Billing error notice, after the statement line"));
    head.appendChild(el("span", null, "accepted"));
    var body = el("div");
    var foot = el("div", "lfoot");
    foot.appendChild(el("span", null, D.letter.after.stats.sentences + " sentences · " + D.letter.after.stats.quotes + " quote · " + D.letter.after.stats.computed + " computed"));
    foot.appendChild(el("span", null, "every sentence sourced"));
    card.appendChild(head);
    card.appendChild(body);
    card.appendChild(foot);
    renderLetterInto(body, D.letter.after, "after");
    $("letter-stack").appendChild(card);
  }

  function evidenceCard(item, extra) {
    var card = el("div", "ev-card pre" + (extra && extra.missing ? " missing" : ""));
    card.appendChild(el("div", "ev-id", extra && extra.missing ? "missing" : item.id));
    card.appendChild(el("div", "ev-label", item.label));
    card.appendChild(el("div", "ev-text", extra && extra.missing ? item.text : item.text));
    return card;
  }

  function renderRail(mode) {
    rail.textContent = "";
    var merchant = D.evidence.filter(function (e) { return e.kind === "merchant"; })[0];
    // the statement line arrives as a pasted evidence item, so match it the same way
    // the bind box does: by id first, then by label
    var statement = D.evidence.filter(function (e) { return e.id === "ev-002"; })[0] ||
      D.evidence.filter(function (e) { return /statement/i.test(e.label || ""); })[0];

    if (merchant) {
      rail.appendChild(evidenceCard({ id: merchant.id, label: merchant.label, text: merchant.text }));
    }

    if (mode === "before") {
      var missing = el("div", "ev-card pre missing");
      missing.appendChild(el("div", "ev-id", "missing"));
      missing.appendChild(el("div", "ev-label", "the statement line"));
      missing.appendChild(el("div", "ev-text", "No document in this case shows the charge, so no letter can print the figure. Paste the line from your statement."));
      rail.appendChild(missing);

      var needs = D.letter.before.needs[0];
      var panel = el("div", "needs");
      panel.appendChild(el("div", "n-label", "gate refusal"));
      panel.appendChild(el("p", null, "The sentence that prints the amount has no evidence behind it. " + (needs && needs.why ? needs.why : "")));
      panel.appendChild(el("div", "n-want", "add: " + (needs ? needs.want : "the statement line showing the charge")));
      rail.appendChild(panel);
    } else if (statement) {
      rail.appendChild(evidenceCard({ id: statement.id, label: statement.label, text: statement.text }));
      var okPanel = el("div", "needs ok");
      okPanel.appendChild(el("div", "n-label", "gate verdict"));
      okPanel.appendChild(el("p", null, "Every sentence is now template text, an exact slice of evidence, or a date the engine computed. The letter builds."));
      okPanel.appendChild(el("div", "n-want", "filed as 01-notice.txt"));
      rail.appendChild(okPanel);
    }
    settle();
  }

  function playBeat(animate, toEnd) {
    clearTimers();
    var extra = document.querySelectorAll("#letter-stack .letter");
    Array.prototype.forEach.call(extra, function (node) {
      if (node.id !== "letter") node.remove();
    });
    $("letter-title").textContent = "Billing error notice, before the statement line";
    renderLetter(D.letter.before, "before");
    renderRail("before");
    beatStatus.textContent = "gate verdict: refused, " + D.letter.before.codes.join(", ").toLowerCase();

    if (animate === false) {
      beatStatus.textContent = "gate verdict: refused, waiting for the statement line";
      return;
    }
    if (reduce) {
      beatStatus.textContent = "gate verdict: refused, one slot unsourced. Paste the statement line to bind it.";
      if (toEnd) renderSecondLetter();
      return;
    }

    later(function () {
      Array.prototype.forEach.call(letterBody.children, function (line) {
        if (line.classList.contains("struck")) line.style.color = "";
      });
      var struck = letterBody.querySelectorAll(".struck").length;
      beatStatus.textContent = struck === 1
        ? "one sentence prints a figure with no document behind it"
        : struck + " sentences print a figure with no document behind them";
    }, 700);

    later(function () {
      if (!toEnd) {
        beatStatus.textContent = "gate verdict: refused, one slot unsourced. Paste the statement line to bind it.";
        return;
      }
      $("letter-title").textContent = "Billing error notice, after the statement line";
      renderLetter(D.letter.after, "after");
      renderRail("after");
      beatStatus.textContent = "gate verdict: accepted, every sentence sourced";
    }, 2400);
  }

  $("letter-more").addEventListener("click", function () {
    letterExpanded = !letterExpanded;
    letterBody.classList.toggle("capped", !letterExpanded);
    this.textContent = letterExpanded ? "collapse the letter" : "read the whole letter (" + D.letter.before.stats.sentences + " sentences)";
  });

  $("beat-replay").addEventListener("click", function () { playBeat(true, true); });

  playBeat(false);

  /* ---------- bind the missing slice, then file the rung ---------- */
  (function () {
    var input = $("bind-input");
    var status = $("bind-status");
    var filed = $("bind-filed");
    var run = $("bind-run");
    var done = false;

    var statement = (D.evidence || []).filter(function (e) {
      return e.id === "ev-002" || /statement/i.test(e.label || "");
    })[0] || {};
    var SOURCE = String(statement.text || "").replace(/\s+/g, " ").trim().toUpperCase();

    // One stored statement record. The bind succeeds only when the pasted line is
    // that record, and a refusal names the part that does not match, so a correct
    // date with the wrong merchant is reported as the wrong merchant and not as a
    // missing one.
    var RECORD = {
      date: (SOURCE.match(/\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b/) || [""])[0],
      store: (SOURCE.match(/#\s*\d+/) || [""])[0].replace(/\s+/g, ""),
      merchant: "NORTHGATE HOME SUPPLY",
      amount: (SOURCE.match(/\b\d+\.\d{2}\b/) || [""])[0],
      descriptor: "KITCHEN MIXER",
      line: SOURCE
    };

    function normalise(text) {
      return String(text || "").toUpperCase().replace(/\s+/g, " ").trim();
    }

    function readLine(t) {
      var date = (t.match(/\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b/) || [""])[0];
      var store = (t.match(/#\s*\d+/) || [""])[0].replace(/\s+/g, "");
      var amount = (t.match(/\b\d+\.\d{2}\b/) || [""])[0];
      var merchant = "";
      var m = t.match(/#\s*\d+/);
      if (m) {
        var words = t.slice(0, t.indexOf(m[0])).trim().split(" ");
        // the date is not part of the merchant, whether or not it is the right date
        words = words.filter(function (w) { return !/^\d{1,2}\/\d{1,2}(\/\d{2,4})?$/.test(w); });
        merchant = words.join(" ").trim();
      }
      return { date: date, store: store, amount: amount, merchant: merchant };
    }

    function check(text) {
      var t = normalise(text);
      if (!t) return { ok: false, why: "empty" };
      if (t === RECORD.line) return { ok: true, how: "the stored line, exactly" };
      var got = readLine(t);
      var faults = [];
      if (!got.date) faults.push("it has no date on it, and the statement line is dated " + RECORD.date);
      else if (RECORD.date && got.date !== RECORD.date) faults.push("the date reads " + got.date + " and the statement shows " + RECORD.date);
      if (!got.merchant) faults.push("it names no merchant before the store number");
      else if (RECORD.merchant && got.merchant !== RECORD.merchant) faults.push("the merchant reads " + got.merchant + " and the statement shows " + RECORD.merchant);
      if (!got.store) faults.push("it carries no store number, and the statement shows " + RECORD.store);
      else if (RECORD.store && got.store !== RECORD.store) faults.push("the store number reads " + got.store + " and the statement shows " + RECORD.store);
      if (!got.amount) faults.push("it has no amount on it, and the charge is " + RECORD.amount);
      else if (RECORD.amount && got.amount !== RECORD.amount) faults.push("the amount reads " + got.amount + " and the statement shows " + RECORD.amount);
      if (t.indexOf(RECORD.descriptor) === -1) faults.push("nothing on it says what was bought, and the statement says " + RECORD.descriptor);
      if (!faults.length) {
        return { ok: false, why: "not the record", faults: [
          "every part is here, but this is not the stored line: the order or the wording differs, and the bind takes the record itself, not a line that resembles it"
        ] };
      }
      return { ok: false, why: "faults", faults: faults };
    }

    function file(how) {
      if (done) return;
      done = true;
      $("letter-title").textContent = "Billing error notice, after the statement line";
      renderLetter(D.letter.after, "after");
      renderRail("after");
      $("beat-status").textContent = "gate verdict: accepted, every sentence sourced";
      var rung = D.ladder.filter(function (r) { return r.id === "01-notice"; })[0] || {};
      var doc = rung.document || "01-notice.txt";
      var when = rung.due_label || rung.due_on || "";
      var cite = rung.citation || "12 CFR 1026.13(b)(1)";
      filed.hidden = false;
      filed.textContent = "";
      filed.appendChild(el("b", null, "Filed: " + doc + "  ·  " + when + "  ·  " + cite));
      filed.appendChild(el("span", null,
        "  Bound from " + how + ". The agent filed this document in the case folder earlier; this page is replaying it, and writes nothing to Box."));
      status.textContent = "bound: this is the statement line";
      status.className = "bind-status ok";
      // the button says it files the rung, so the ladder has to agree
      if (ladderRows.length) {
        var first = ladderRows[0];
        first.pill.textContent = "filed";
        first.pill.className = "pill filed";
        if (first.doc) first.doc.hidden = false;
        clock.started = true;
        clock.elapsed = Math.max(clock.elapsed, clock.per);
        paintClock();
      }
      var filedNote = $("letter-filed");
      if (filedNote) {
        filedNote.hidden = false;
        filedNote.textContent = "Filed to the case folder as " + doc + " on " + when + ".";
      }
      // the letter this rebuilds is at the top of the page, so bring it into view
      // and mark the lines the bind just made true
      var hero = $("letter");
      if (hero && hero.scrollIntoView) {
        hero.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
      }
      // the lines the bind just made true are the ones the gate refused a moment ago
      var was = (D.letter.before.sentences || []).filter(function (s) { return s.status === "refused"; })
        .map(function (s) { return s.template_id; }).filter(Boolean);
      was.forEach(function (id) {
        Array.prototype.forEach.call(document.querySelectorAll('#letter-body .line[data-template="' + id + '"]'), function (node) {
          node.classList.add("flash");
          window.setTimeout(function () { node.classList.remove("flash"); }, 1800);
        });
      });
      input.disabled = true;
      run.disabled = true;
    }

    function attempt() {
      if (done) return;
      var verdict = check(input.value);
      if (verdict.ok) return file(verdict.how);
      status.className = "bind-status bad";
      if (verdict.why === "empty") {
        status.textContent = "Nothing pasted. The sentence stays refused.";
        return;
      }
      var faults = verdict.faults.map(function (f) { return f.charAt(0).toUpperCase() + f.slice(1); });
      status.textContent = "";
      status.appendChild(el("p", "bind-why", "Not the statement line. Each line below is one reason:"));
      var list = el("ul", "bind-faults");
      faults.forEach(function (f) { list.appendChild(el("li", null, f + ".")); });
      status.appendChild(list);
      var tail = el("p", "bind-why", "The figure has to come off the statement itself, so this does not bind.");
      status.appendChild(tail);
      status.className = "bind-status bad";
      if (done) return;
      return;
      /* eslint-disable no-unreachable */
      status.textContent = "Not the statement line. " + faults.join(". ") + "." +
        " The figure has to come off the statement itself, so this does not bind.";
    }

    $("bind-show").addEventListener("click", function () {
      var box = $("bind-source");
      box.hidden = false;
      box.textContent = "The statement line, as the agent received it:  " + String(statement.text || "").trim();
    });
    run.addEventListener("click", attempt);
    input.addEventListener("keydown", function (event) {
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") attempt();
    });
  })();

  /* ---------- requirements table ---------- */
  (function () {
    var body = $("req-table").querySelector("tbody");
    D.ladder.forEach(function (rung) {
      var tr = el("tr");
      var name = el("td", null, rung.name);
      name.setAttribute("data-label", "Rung");
      tr.appendChild(name);
      var when = el("td", null, rung.due_label);
      when.setAttribute("data-label", "Date");
      tr.appendChild(when);
      var cite = el("td");
      cite.setAttribute("data-label", "Source of the date");
      cite.appendChild(el("span", "cite", rung.citation));
      tr.appendChild(cite);
      var need = el("td", "need");
      need.setAttribute("data-label", "Evidence it needs");
      var specs = D.gate.slot_specs;
      var wanted = rung.requires
        .filter(function (name) { return specs[name]; })
        .map(function (name) { return specs[name].label; });
      need.textContent = wanted.join(", ");
      tr.appendChild(need);
      body.appendChild(tr);
    });
  })();

  /* ---------- the worked sample, one step per tab ---------- */
  (function () {
    var host = $("timeline");
    var bar = el("div", "tabbar");
    bar.setAttribute("role", "tablist");
    bar.setAttribute("aria-label", "One tab per filed document");
    var panels = el("div", "tabpanels");

    function select(index, silent) {
      if (!silent && D.documents[index] && window.history && history.replaceState) {
        history.replaceState(null, "", "#" + String(D.documents[index].filename).replace(/\.txt$/, ""));
      }
      Array.prototype.forEach.call(bar.children, function (tab, i) {
        tab.classList.toggle("active", i === index);
        tab.setAttribute("aria-selected", i === index ? "true" : "false");
        tab.tabIndex = i === index ? 0 : -1;
      });
      Array.prototype.forEach.call(panels.children, function (panel, i) {
        panel.hidden = i !== index;
      });
    }

    // a reload on desktop lands on the document that was open, like the section tabs
    var wanted = (window.location.hash || "").slice(1);
    var startAt = 0;
    var linked = false;
    D.documents.forEach(function (doc, index) {
      if (wanted && String(doc.filename).replace(/\.txt$/, "") === wanted) { startAt = index; linked = true; }
    });

    D.documents.forEach(function (doc, index) {
      var tab = el("button", "tab", String(doc.filename).replace(/\.txt$/, ""));
      tab.type = "button";
      tab.setAttribute("role", "tab");
      tab.id = "doctab-" + index;
      tab.setAttribute("aria-controls", "docpanel-" + index);
      tab.addEventListener("click", function () { select(index); });
      bar.appendChild(tab);

      var panel = el("div", "tabpanel");
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", "doctab-" + index);
      panel.id = "docpanel-" + index;

      var head = el("div", "tl-head");
      head.appendChild(el("h3", null, doc.filename));
      var cite = el("span", "cite");
      cite.innerHTML = citeCase(doc.citation);
      head.appendChild(cite);
      head.appendChild(el("span", "when", doc.filed_at.replace("T", " ").slice(0, 16)));
      panel.appendChild(head);

      var text = doc.text || "";
      var chips = el("div", "ev-chips");
      D.evidence.forEach(function (ev) {
        if (text.indexOf(ev.text.slice(0, 24)) >= 0) {
          chips.appendChild(el("span", "ev-chip", ev.id + " " + ev.label));
        }
      });
      if (chips.children.length) panel.appendChild(chips);
      panel.appendChild(el("pre", "tl-doc", text));
      panels.appendChild(panel);
    });

    bar.addEventListener("keydown", function (event) {
      var tabs = Array.prototype.slice.call(bar.children);
      var current = tabs.indexOf(document.activeElement);
      if (current < 0) return;
      var next = event.key === "ArrowRight" ? current + 1 : event.key === "ArrowLeft" ? current - 1 : -1;
      if (next < 0) return;
      event.preventDefault();
      var target = tabs[(next + tabs.length) % tabs.length];
      target.focus();
      select(tabs.indexOf(target));
    });

    host.appendChild(bar);
    host.appendChild(panels);
    select(startAt, true);
    if (linked) {
      // a link to a document lands on the document, not on the top of the page
      window.setTimeout(function () {
        // the section tabs are built after this block, so the panel is opened here
        var buttons = document.querySelectorAll("#section-tabs .stab");
        Array.prototype.forEach.call(buttons, function (b, i) {
          if (b.textContent.trim().toLowerCase() === "sample") b.click();
        });
        var tab = document.getElementById("doctab-" + startAt);
        if (!tab) return;
        // switching the section rewrites the hash to #sample, which loses the document the
        // reader asked for: put the document's own hash back
        var wantedName = String(D.documents[startAt].filename).replace(/\.txt$/, "");
        if (window.history && history.replaceState) history.replaceState(null, "", "#" + wantedName);
        // then bring the document's tab into view, in its own bar and on the screen, just
        // under the sticky chrome rather than under it
        if (bar.scrollTo) bar.scrollTo({ left: Math.max(0, tab.offsetLeft - 12), behavior: "auto" });
        var chrome = 0;
        [document.querySelector(".nav"), document.getElementById("section-tabs")].forEach(function (node) {
          if (!node) return;
          var cs = getComputedStyle(node);
          if (cs.display !== "none" && (cs.position === "sticky" || cs.position === "fixed")) {
            chrome += node.getBoundingClientRect().height;
          }
        });
        var y = bar.getBoundingClientRect().top + window.scrollY - Math.round(chrome) - 8;
        window.scrollTo({ top: Math.max(0, y), behavior: "auto" });
      }, 120);
    }
  })();

  /* ---------- portrait: one section per tab ----------
     On a phone the page is not a column to scroll, it is eight panels behind one
     tab bar. Every panel owns its content: the hero keeps the headline and the
     CTA, the letter panel moves into the refusal tab, the ladder and clock into
     the ladder tab, the folder card into the case-file tab. Nothing is duplicated
     and nothing is dropped: wide layouts get the original DOM back. */
  (function () {
    var host = $("section-tabs");
    var main = document.querySelector("main.shell");
    var hero = $("hero");
    if (!host || !main || !hero) return;
    var heroCopy = hero.querySelector(".hero-copy");
    var heroSide = hero.querySelector(".hero-side");
    if (!heroCopy || !heroSide) return;

    var PLAN = [
      { id: "start", label: "Start", hash: "#hero", nodes: [hero] },
      { id: "claim", label: "Claim", hash: "#claim-boxes", nodes: [$("claim-boxes")] },
      { id: "ladder", label: "Ladder", hash: "#rail", nodes: [heroSide.querySelector(".ladder"), heroSide.querySelector(".clock-bar"), heroSide.querySelector("#demo-note")], hide: [$("rail")] },
      { id: "gate", label: "Gate", hash: "#gate", nodes: [$("gate")] },
      { id: "refusal", label: "Refusal", hash: "#refusal", nodes: [heroSide.querySelector(".panel"), $("refusal")] },
      { id: "sample", label: "Sample", hash: "#sample", nodes: [$("sample")] },
      { id: "figure", label: "Figure", hash: "#scale-band", nodes: [$("scale-band")] },
      { id: "proof", label: "Case file", hash: "#proof", nodes: [$("proof"), heroSide.querySelector(".folder"), document.querySelector("main.shell > footer")] }
    ];

    var built = null;
    var mq = window.matchMedia("(max-width: 780px)");

    // in-page links point at sections that now live inside a panel, so a click has
    // to open the panel that owns the target before scrolling to it
    function anchorTab(event) {
      if (!built) return;
      var link = event.target && event.target.closest ? event.target.closest('a[href^="#"]') : null;
      if (!link) return;
      var id = (link.getAttribute("href") || "").slice(1);
      if (!id) return;
      var target = document.getElementById(id);
      if (!target) return;
      var panel = target.closest(".ptab");
      if (!panel) return;
      var index = -1;
      built.forEach(function (entry, i) { if (entry.panel === panel) index = i; });
      if (index < 0) return;
      event.preventDefault();
      pick(index, false);
      if (window.history && history.replaceState) history.replaceState(null, "", "#" + id);
      jumpTo(target);
    }

    // the bar is two rows on a phone and one on a tablet, so measure it rather than
    // carrying a constant: a fixed offset clipped the panel under the bar
    function tabOffset() {
      var nav = document.querySelector(".nav");
      var navH = nav ? Math.max(0, nav.getBoundingClientRect().height) : 0;
      // every sticky bar the page is showing, not just the tab bar: between 781 and 1000
      // the wayfinding is the plain-anchor strip, and it covers the top of the page too
      var bars = [document.getElementById("section-tabs"), document.querySelector(".strip")];
      var barH = 0;
      bars.forEach(function (bar) {
        if (!bar) return;
        var cs = getComputedStyle(bar);
        if (cs.display === "none") return;
        if (cs.position !== "sticky" && cs.position !== "fixed") return;
        barH += bar.getBoundingClientRect().height;
      });
      return Math.round(navH + barH);
    }

    // one offset for every anchor on the page, published so native jumps use it too, and
    // the nav's own height published separately so the sticky strip and the tab bar sit
    // under it exactly instead of under a number typed once
    function publishOffset() {
      var value = tabOffset();
      var nav = document.querySelector(".nav");
      var navH = nav ? Math.round(nav.getBoundingClientRect().height) : 0;
      document.documentElement.style.setProperty("--anchor", value + "px");
      if (navH) document.documentElement.style.setProperty("--nav", navH + "px");
      return value;
    }
    publishOffset();
    window.addEventListener("resize", publishOffset);
    // a reload straight onto an anchor is the browser's own jump, taken before the nav has
    // its final height, so it lands a little under the chrome: redo it once, measured
    function rejumpOnLoad() {
      publishOffset();
      var hash = window.location.hash;
      if (!hash || hash.length < 2) return;
      var target = document.getElementById(hash.slice(1));
      if (target) jumpTo(target);
    }
    window.addEventListener("load", rejumpOnLoad);
    // the nav is a font's height away from being right until the fonts have loaded, and a
    // jump on reload uses this offset before any of that has settled
    if (document.fonts && document.fonts.ready && document.fonts.ready.then) {
      document.fonts.ready.then(publishOffset);
    }
    if (window.requestAnimationFrame) window.requestAnimationFrame(publishOffset);

    // the only place that scrolls: an element lands just under the sticky chrome, at the
    // same offset for every anchor and every tab. The gate used to land on its input field
    // instead of its heading, which put the panel top and the section heading off the screen.
    function jumpTo(element) {
      if (!element) return;
      var offset = tabOffset();
      var top = element.getBoundingClientRect().top + window.scrollY - offset;
      window.scrollTo({ top: Math.max(0, top), behavior: reduce ? "auto" : "smooth" });
    }

    function panelFor(hash) {
      if (!built || !hash) return -1;
      var target = document.getElementById(hash);
      if (!target) return -1;
      var panel = target.closest(".ptab");
      var index = -1;
      built.forEach(function (entry, i) { if (entry.panel === panel) index = i; });
      return index;
    }

    function build() {
      if (built) return built;
      var cursor = host.nextSibling;
      var panels = PLAN.map(function (plan, index) {
        var panel = el("div", "ptab");
        panel.id = "ptab-" + plan.id;
        panel.setAttribute("role", "tabpanel");
        panel.setAttribute("aria-labelledby", "stab-" + plan.id);
        var button = el("button", "stab", plan.label);
        button.type = "button";
        button.setAttribute("role", "tab");
        button.id = "stab-" + plan.id;
        button.setAttribute("aria-controls", panel.id);
        button.addEventListener("click", function () { pick(index, true); });
        host.appendChild(button);
        // panels go straight under the tab bar, in order, so the footer stays last
        main.insertBefore(panel, cursor);
        (plan.hide || []).forEach(function (node) {
          if (node) { node.__hid = node.style.display; node.style.display = "none"; }
        });
        var moved = plan.nodes.filter(Boolean).map(function (node) {
          var home = { node: node, parent: node.parentNode, next: node.nextSibling, hid: false };
          panel.appendChild(node);
          // a section whose whole content moved into a panel would otherwise leave an empty gap
          if (node.tagName === "SECTION" && !node.children.length) {
            home.hid = node.style.display;
            node.style.display = "none";
          }
          return home;
        });
        return { panel: panel, button: button, moved: moved, hide: plan.hide || [], hash: plan.hash };
      });
      built = panels;
      document.addEventListener("click", anchorTab);
      return panels;
    }

    function teardown() {
      if (!built) return;
      built.forEach(function (entry) {
        (entry.hide || []).forEach(function (node) {
          if (node) node.style.display = node.__hid || "";
        });
        entry.moved.forEach(function (home) {
          if (home.hid !== false) home.node.style.display = home.hid;
          if (home.next && home.next.parentNode === home.parent) home.parent.insertBefore(home.node, home.next);
          else home.parent.appendChild(home.node);
        });
        if (entry.panel.parentNode) entry.panel.parentNode.removeChild(entry.panel);
        if (entry.button.parentNode) entry.button.parentNode.removeChild(entry.button);
      });
      document.removeEventListener("click", anchorTab);
      built = null;
    }

    function pick(index, scroll, silent) {
      if (!built) return;
      built.forEach(function (entry, i) {
        entry.panel.classList.toggle("active", i === index);
        entry.button.classList.toggle("active", i === index);
        entry.button.setAttribute("aria-selected", i === index ? "true" : "false");
        entry.button.tabIndex = i === index ? 0 : -1;
      });
      var bar = built[index].button.parentNode;
      if (bar && bar.scrollTo) {
        var button = built[index].button;
        var left = button.offsetLeft - (bar.clientWidth - button.offsetWidth) / 2;
        bar.scrollTo({ left: Math.max(0, left), behavior: reduce ? "auto" : "smooth" });
      }
      if (!silent && built[index].hash && window.history && history.replaceState) {
        history.replaceState(null, "", built[index].hash);
      }
      if (scroll) {
        // switch, then measure, then scroll: the panel that just became active changes the
        // height of the page, and a coordinate taken before that lands inside the panel
        var panel = built[index].panel;
        void panel.offsetHeight;
        requestAnimationFrame(function () { jumpTo(panel); });
      }
    }

    host.addEventListener("keydown", function (event) {
      if (!built) return;
      var buttons = built.map(function (entry) { return entry.button; });
      var current = buttons.indexOf(document.activeElement);
      if (current < 0) return;
      var next = event.key === "ArrowRight" ? current + 1 : event.key === "ArrowLeft" ? current - 1 : -1;
      if (next < 0) return;
      event.preventDefault();
      var target = (next + buttons.length) % buttons.length;
      buttons[target].focus();
      pick(target, true);
    });

    function apply() {
      if (mq.matches) {
        build();
        if (!built.some(function (entry) { return entry.panel.classList.contains("active"); })) {
          var fromHash = panelFor((window.location.hash || "").slice(1));
          // the first build never writes the hash: writing it scrolled the page on load,
          // which put the headline under the sticky bar on the first screen
          pick(fromHash >= 0 ? fromHash : 0, false, true);
        }
        heroSide.style.display = built ? "none" : "";
      } else {
        teardown();
        heroSide.style.display = "";
      }
    }

    apply();
    if (mq.addEventListener) mq.addEventListener("change", apply);
    else if (mq.addListener) mq.addListener(apply);
  })();

  /* the landing's own footer: the folder link comes from the case data. The link was made
     by the folder's owner in Box, not by the agent, and it opens signed out: a reader can
     check the filing instead of taking the page's word for it. */
  (function () {
    var link = $("land-box");
    if (link && D.box_folder && D.box_folder.url) link.href = D.box_folder.url;
  })();

  /* ---------- the proof, on the first screen of the Start panel ----------
     A four-line letter that is refused, with the verdict beside it. The lines are
     the sample's own sentences, in order, and the line that fails is the one the
     gate refused; nothing here is written for the card. */
  (function () {
    var host = $("proof-mini");
    if (!host || !D.letter || !D.letter.before) return;
    var before = D.letter.before;
    var sentences = (before.sentences || []).filter(function (s) { return (s.text || "").trim(); });
    var refused = sentences.filter(function (s) { return s.status === "refused"; })[0];
    var ok = sentences.filter(function (s) { return s.status !== "refused"; });
    var card = el("div", "mini");
    var head = el("div", "mini-head");
    head.appendChild(el("span", null, "Billing error notice"));
    head.appendChild(el("span", null, "draft \u00b7 gated"));
    card.appendChild(head);
    var body = el("div", "mini-body");
    [ok[0], ok[2], ok[3]].filter(Boolean).forEach(function (s) {
      body.appendChild(el("p", "mini-line", s.text));
    });
    if (refused) {
      var line = el("p", "mini-line struck");
      // the full letter prints the refused line with the value the user typed, and the
      // strike says the document behind it is missing; the card does the same
      var acceptedByTemplate = {};
      ((D.letter.after && D.letter.after.sentences) || []).forEach(function (s) {
        if (s.template_id) acceptedByTemplate[s.template_id] = s.text;
      });
      var shown = refused.text;
      if (refused.template_id && acceptedByTemplate[refused.template_id]) shown = acceptedByTemplate[refused.template_id];
      var span = el("span", null, shown);
      line.appendChild(span);
      body.appendChild(line);
    }
    card.appendChild(body);
    var foot = el("div", "mini-foot");
    foot.appendChild(el("span", "mini-verdict", before.accepted ? "accepted" : "refused"));
    var why = refused && refused.codes && refused.codes.length
      ? (before.code_meanings && before.code_meanings[refused.codes[0].code || refused.codes[0]] || refused.codes[0].code || refused.codes[0])
      : "";
    foot.appendChild(el("span", "mini-why", why || "one sentence has no source"));
    card.appendChild(foot);
    host.appendChild(card);
  })();

  // A row that is only a slot, or a salutation wrapped around one, says nothing the missing
  // list does not already say, so it is collapsed into that list rather than repeated six
  // times under six different slot names.
  function isSlotRow(text) {
    var bare = String(text || "").replace(/\u2039[a-z_0-9]+\u203a/g, "").replace(/\s+/g, " ").trim();
    return bare.replace(/[^A-Za-z]/g, "").length < 12;
  }

  function longDay(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    if (!m) return String(iso || "");
    var months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
    return Number(m[3]) + " " + months[Number(m[2]) - 1] + " " + m[1];
  }

  /* ---------- the visitor's own case ----------
     Their two pastes, the same gate, nothing sent anywhere. The result lists every
     sentence with its verdict and then the slots nothing in their pastes can fill, so
     the answer is "here is what is missing", never "here is your letter". */
  (function () {
    var run = $("own-run");
    var out = $("own-result");
    if (!run || !out) return;
    run.addEventListener("click", function () {
      var statementLine = ($("own-line") || {}).value || "";
      var message = ($("own-message") || {}).value || "";
      var date = ($("own-date") || {}).value || "";
      out.textContent = "";
      // a checker that did not load must say so: a button that does nothing and says
      // nothing is the worst of the three possible outcomes
      if (!window.KasekaIntake || typeof window.KasekaIntake.build !== "function") {
        out.appendChild(el("p", "own-missing",
          "The own-case checker did not load in this browser, so nothing was run and nothing was checked. Nothing was sent anywhere either, and the rest of the page does not depend on it."));
        return;
      }
      var need = [];
      if (!message.trim()) need.push("the merchant's refusal");
      if (!statementLine.trim()) need.push("the statement line");
      if (!date) need.push("the statement's date");
      if (need.length) {
        var named = need.length === 1 ? need[0] : need.slice(0, -1).join(", ") + " and " + need[need.length - 1];
        // the date's explanation belongs to the case where the date is what is missing, not
        // to every message the box can print
        var because = date ? "" : " The date is one of the three because the 60-day window and the acknowledgment deadline are computed from it, and a sentence that prints no date is not a sentence.";
        out.appendChild(el("p", "own-missing",
          "Not run: " + named + (need.length === 1 ? " is" : " are") + " still needed." + because));
        return;
      }
      var built = window.KasekaIntake.build({
        statementLine: statementLine,
        merchantMessage: message,
        statementDate: date || null,
        noticeDate: (function () {
          // the notice a visitor would send today, not the day this page was built
          var d = new Date();
          var m = d.getMonth() + 1, day = d.getDate();
          return d.getFullYear() + "-" + (m < 10 ? "0" : "") + m + "-" + (day < 10 ? "0" : "") + day;
        })()
      }, D);
      var verdict = built.verdict;
      var codes = verdict.codes || [];
      var windowCode = null;
      (verdict.sentences || []).forEach(function (sentence) {
        (sentence.codes || []).forEach(function (code) {
          if (code.code === "WINDOW_CLOSED" && !windowCode) windowCode = code;
        });
      });
      // the answer to "is this worth doing" comes first, in a sentence
      if (windowCode) {
        out.appendChild(el("p", "own-window",
          "The window closed on " + longDay(windowCode.window_closed) + ", which is before this notice's date of " +
          longDay(windowCode.letter_date) + ", so this statement can no longer be disputed this way. " +
          "The letter below is what the gate would refuse, and this is why."));
      }
      var why = [];
      if (codes.indexOf("MISSING_SLOT") !== -1) {
        why.push(built.missing.length + (built.missing.length === 1 ? " slot has" : " slots have") + " nothing behind " +
          (built.missing.length === 1 ? "it" : "them"));
      }
      if (codes.indexOf("EMPTY_COMPUTED") !== -1) why.push("a date it prints has nothing to compute it from");
      if (codes.indexOf("DATE_ORDER") !== -1) why.push("it cites a document dated after the notice itself");
      if (windowCode) why.push("the statement's window had already closed");
      var head = el("div", "own-verdict " + (verdict.accepted ? "ok" : "refused"),
        verdict.accepted
          ? "Accepted: every sentence traces to a source, and the notice could be sent."
          : "Refused: the notice does not build. " +
            (why.length ? why.join(", and ") + "." : "a sentence in it traces to nothing."));
      out.appendChild(head);

      // what is missing, directly under the verdict: it is the answer to the question the
      // visitor asked, and it names the same slots the rows below would repeat
      if (built.missing.length) {
        var names = built.missing.map(function (m) { return m.label; });
        out.appendChild(el("p", "own-missing",
          "What your pastes do not carry, and what the notice would need: " + names.join(", ") + ". " +
          "Each of those is a slot the letter prints, and a slot with nothing behind it is why the letter does not build."));
      }

      var list = el("ul", "own-list");
      verdict.sentences.slice(0, 24).forEach(function (sentence) {
        if (sentence.status === "refused" && isSlotRow(sentence.text)) return;
        var li = el("li");
        var tag = el("span", "tag " + (sentence.status === "refused" ? "refused" : "ok"),
          sentence.status === "refused" ? "refused" : "ok");
        var body = el("span", null, sentence.text || "");
        li.appendChild(tag);
        li.appendChild(body);
        list.appendChild(li);
      });
      out.appendChild(list);
      out.appendChild(el("p", "own-foot",
        "Built from your two pastes in this browser. Nothing was sent, uploaded or filed, and no letter was written for you."));
    });
  })();

  /* ---------- sections come in as they are reached ---------- */
  (function () {
    var bands = Array.prototype.slice.call(document.querySelectorAll(".band"));
    if (!bands.length) return;
    if (reduce || !("IntersectionObserver" in window)) {
      bands.forEach(function (band) { band.classList.add("in"); });
      return;
    }
    var watcher = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          watcher.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -12% 0px", threshold: 0.06 });
    bands.forEach(function (band) { watcher.observe(band); });
  })();

  // a citation is quoted, not shouted: inside an upper-case label the paragraph letter
  // has to stay lower case, or 1026.13(b)(1) prints as 1026.13(B)(1)
  function citeCase(text) {
    return String(text).replace(/(\d+\s*CFR\s*[\d.]+(?:\([a-z0-9]+\))*)/g, '<span class="cite-case">$1</span>');
  }

  /* ---------- counters ---------- */
  (function () {
    var data = [
      { value: 142, prefix: "$", suffix: ".00", cap: "at stake in the worked sample" },
      { value: 60, prefix: "", suffix: "", cap: "days on the notice window, 12 CFR 1026.13(b)(1)" },
      { value: D.documents.length, prefix: "", suffix: "", cap: "numbered documents filed in the folder" },
      { value: D.evidence_panel.model.calls, prefix: "", suffix: "", cap: "model calls, the whole case ran on templates" }
    ];
    var host = $("counters");
    var cells = data.map(function (d) {
      var cell = el("div", "counter");
      var num = el("div", "num", d.prefix + "0" + d.suffix);
      cell.appendChild(num);
      var cap = el("div", "cap");
      cap.innerHTML = citeCase(d.cap);
      cell.appendChild(cap);
      host.appendChild(cell);
      return { num: num, d: d };
    });

    counterCells = cells;
    fillCounters();
  })();

  /* ---------- reveal on scroll ----------
   * One pass over the page on load, on scroll and on resize. No observer, so the
   * page behaves the same in a screenshot, a print and a real browser.
   */
  function fillCounters() {
    counterCells.forEach(function (c) {
      c.num.textContent = c.d.prefix + c.d.value + c.d.suffix;
    });
  }

  // No count-up: the page has two animations and both are on load. The figures
  // are simply there when the section is read.
  function countUp() {
    if (countersDone) return;
    countersDone = true;
    fillCounters();
    return;
  }




  /* ---------- proof ---------- */
  (function () {
    var list = $("folder-list");
    var box = D.box_folder || {};
    var fromBox = boxItems();
    var entries = fromBox || D.folder.map(function (i) {
      return { name: i.name, type: i.dir ? "folder" : "file", size: i.bytes, modified_at: null };
    });
    entries.forEach(function (item) {
      var li = el("li");
      li.appendChild(el("span", null, item.name));
      var right = item.type === "folder" ? "folder" : bytes(item.size);
      li.appendChild(el("span", null, right));
      list.appendChild(li);
    });
    if (fromBox) {
      var ev = (box.evidence_items || []).length;
      $("folder-note").textContent =
        "This list is the Box folder as the connector returned it at " + stamp(box.listed_at, true) + ": " +
        entries.filter(function (i) { return i.type !== "folder"; }).length + " files here" +
        (ev ? " and " + ev + " in 01-evidence" : "") +
        ". The sizes are Box's. The folder was uploaded and read at that time, after these documents were filed. The times shown are when the listing was read, not when Box says each file was uploaded.";
    } else {
      $("folder-note").textContent =
        "No Box listing was read for this build, so this list is the local folder and claims nothing about Box.";
    }
    if (D.box_folder && D.box_folder.url) {
      var open = $("box-folder-link");
      open.href = D.box_folder.url;
      open.textContent = "Open this folder in Box";
      open.hidden = false;
      // checked signed out: the link opens the folder with no login, so say that plainly
      $("box-folder-caption").textContent = "Filed by the agent through the connector, and read back as the listing above. The folder is open by link, made by its owner in Box rather than by the agent, and it opens with no login: the same six documents are in it, so the filing can be checked here rather than taken on trust. The case in it is synthetic.";
      $("box-folder-caption").hidden = false;
    }

    var boxEvidence = ((D.box_folder && D.box_folder.evidence_items) || []).length;
    var kv = $("evidence-kv");
    var panel = D.evidence_panel;
    var rows = [
      ["case", panel.case_id],
      ["rail", panel.rail],
      ["status", panel.status],
      ["compute required", panel.sprite_state === "not_created" ? "none" : panel.sprite_state],
      ["items in the folder", panel.folder.files + " items: " + panel.folder.documents_filed +
        " documents and the state file, plus the 01-evidence folder" +
        (boxEvidence ? ", which holds " + boxEvidence + " files in Box" : "")],
      ["documents filed", panel.folder.documents_filed],
      ["evidence items", panel.folder.evidence_items],
      ["letters accepted", panel.gate.letters_accepted + " of " + panel.gate.letters_built],
      ["refusals logged", panel.gate.refusals],
      ["model calls", panel.model.calls],
      ["model cost", "$" + panel.model.cost_usd],
      ["next action", panel.clock.next_action_at || "none, case closed"]
    ];
    rows.forEach(function (row) {
      var dt = el("dt", null, row[0]);
      var dd = el("dd", null, String(row[1]));
      kv.appendChild(dt);
      kv.appendChild(dd);
    });
    $("evidence-note").textContent =
      "The case file, the gate and the letters are static. Nothing on this page needs a running agent, which is why the case still reads when the compute stops.";
    $("foot-meta").textContent = "worked sample · built " + (D.built_at || "").slice(0, 10);
  })();
})();
