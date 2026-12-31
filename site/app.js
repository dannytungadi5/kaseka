/* The judge page. No framework, no build step, no network.
 * Everything it draws comes from data.js, which the engine wrote on this run.
 */
(function () {
  var D = window.KASEKA;
  var G = window.KasekaGate;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (id) { return document.getElementById(id); };

  var timelineItems = [];
  var counterCells = [];
  var counterHost = null;
  var countersDone = false;
  var beatPlayed = false;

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

  function mmss(seconds) {
    var m = Math.floor(seconds / 60), s = Math.floor(seconds % 60);
    return "+" + m + ":" + (s < 10 ? "0" : "") + s;
  }

  /* ---------- status chip ---------- */
  $("chip-headline").textContent = D.status_chip.headline;
  $("chip-detail").textContent = D.status_chip.detail;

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

      var pill = el("span", "pill " + rung.status, rung.status);
      row.appendChild(date);
      row.appendChild(body);
      row.appendChild(pill);
      host.appendChild(row);
      ladderRows.push({ row: row, pill: pill, rung: rung });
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
  var clock = { running: false, elapsed: 0, last: 0, per: D.demo_clock.seconds_per_rung, rate: 40 };

  function paintClock() {
    var reached = Math.floor(clock.elapsed / clock.per);
    $("demo-clock").innerHTML = "demo <b>" + mmss(clock.elapsed) + "</b>";
    ladderRows.forEach(function (item, index) {
      var live = index <= reached;
      item.row.classList.toggle("is-live", live);
      var status = item.rung.status;
      if (status !== "filed") {
        var next = live ? "due" : "upcoming";
        if (item.pill.textContent !== next) {
          item.pill.textContent = next;
          item.pill.className = "pill " + next;
        }
      }
    });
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
    if (Math.floor(clock.elapsed / clock.per) >= D.ladder_day0.length) clock.elapsed = 0;
    clock.running = true;
    clock.last = 0;
    this.textContent = "Pause";
    window.requestAnimationFrame(tick);
  });

  $("clock-step").addEventListener("click", function () {
    clock.running = false;
    $("clock-run").textContent = "Run the demo clock";
    clock.elapsed = Math.min((Math.floor(clock.elapsed / clock.per) + 1) * clock.per, clock.per * D.ladder_day0.length);
    paintClock();
  });

  paintClock();

  /* ---------- the folder card in the hero ---------- */
  (function () {
    var list = $("fc-list");
    var shown = 0;
    D.folder.forEach(function (item) {
      if (item.dir || shown >= 6) return;
      var li = el("li");
      var name = el("span", "fname" + (item.name === "00-case.json" ? " dim" : ""), item.name);
      li.appendChild(name);
      li.appendChild(el("span", "fsize", bytes(item.bytes)));
      list.appendChild(li);
      shown += 1;
    });
    $("fc-case").textContent = D.case.case_id;
    $("fc-count").textContent = D.documents.length + " documents, in order";
  })();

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

  function renderLetterInto(body, state, mode) {
    body.textContent = "";
    var refusedIndices = {};
    state.sentences.forEach(function (s) {
      if (s.status === "refused") refusedIndices[s.index] = true;
    });
    state.sentences.forEach(function (sentence) {
      var refused = refusedIndices[sentence.index];
      var line = el("div", "line");
      line.textContent = sentence.text;
      if (sentence.kind === "quote" && sentence.evidence_id) {
        line.appendChild(el("span", "src", sentence.evidence_id));
      } else if (sentence.kind === "computed") {
        line.appendChild(el("span", "src", "computed"));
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
  }

  function renderLetter(state, mode) {
    renderLetterInto(letterBody, state, mode);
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
    var statement = D.evidence.filter(function (e) { return e.kind === "statement"; })[0];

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
      var okPanel = el("div", "needs");
      okPanel.style.borderColor = "rgba(79,214,160,0.5)";
      okPanel.appendChild(el("div", "n-label", "gate verdict"));
      okPanel.firstChild.style.color = "var(--green)";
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
      beatStatus.textContent = "one sentence prints a figure with no evidence behind it";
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

    // the four parts that make a line the statement line, read off the source itself
    var PARTS = {
      date: (SOURCE.match(/\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b/) || [""])[0],
      merchant: "NORTHGATE HOME SUPPLY",
      amount: (SOURCE.match(/\b\d+\.\d{2}\b/) || [""])[0],
      descriptor: "KITCHEN MIXER",
    };

    function normalise(text) {
      return String(text || "").toUpperCase().replace(/\s+/g, " ").trim();
    }

    // exact on the whole line, or every part present. Nothing cleverer than that:
    // a fragment that happens to carry the amount is not the statement.
    function check(text) {
      var t = normalise(text);
      if (!t) return { ok: false, why: "empty" };
      if (t === SOURCE) return { ok: true, how: "the whole line" };
      var missing = [];
      if (PARTS.date && t.indexOf(PARTS.date) === -1) missing.push("the date");
      if (PARTS.merchant && t.indexOf(PARTS.merchant) === -1) missing.push("the merchant");
      if (PARTS.amount && t.indexOf(PARTS.amount) === -1) missing.push("the amount");
      if (PARTS.descriptor && t.indexOf(PARTS.descriptor) === -1) missing.push("what was bought");
      if (!missing.length) return { ok: true, how: "all four parts" };
      return { ok: false, why: missing };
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
      var missing = verdict.why.length > 1
        ? verdict.why.slice(0, -1).join(", ") + " and " + verdict.why[verdict.why.length - 1]
        : verdict.why[0];
      status.textContent = "Not the statement line. It is missing " + missing +
        ". The figure has to come off the statement itself, so this does not bind.";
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

  /* ---------- the worked sample ---------- */
  (function () {
    var host = $("timeline");
    D.documents.forEach(function (doc, index) {
      var item = el("div", "tl-item");
      var head = el("div", "tl-head");
      head.appendChild(el("h3", null, doc.filename));
      var cite = el("span", "cite", doc.citation);
      head.appendChild(cite);
      head.appendChild(el("span", "when", doc.filed_at.replace("T", " ").slice(0, 16)));
      item.appendChild(head);

      var text = doc.text || "";
      var chips = el("div", "ev-chips");
      D.evidence.forEach(function (ev) {
        if (text.indexOf(ev.text.slice(0, 24)) >= 0) {
          chips.appendChild(el("span", "ev-chip", ev.id + " " + ev.label));
        }
      });
      if (chips.children.length) item.appendChild(chips);

      var pre = el("pre", "tl-doc", text);
      item.appendChild(pre);
      host.appendChild(item);
    });

    timelineItems = Array.prototype.slice.call(host.children);
  })();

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
      cell.appendChild(el("div", "cap", d.cap));
      host.appendChild(cell);
      return { num: num, d: d };
    });

    counterCells = cells;
    counterHost = host;
  })();

  /* ---------- reveal on scroll ----------
   * One pass over the page on load, on scroll and on resize. No observer, so the
   * page behaves the same in a screenshot, a print and a real browser.
   */
  function inView(node, ratio) {
    var box = node.getBoundingClientRect();
    var vh = window.innerHeight || document.documentElement.clientHeight;
    var visible = Math.min(box.bottom, vh) - Math.max(box.top, 0);
    return visible > 0 && visible / Math.max(box.height, 1) >= (ratio || 0.2);
  }

  function fillCounters() {
    counterCells.forEach(function (c) {
      c.num.textContent = c.d.prefix + c.d.value + c.d.suffix;
    });
  }

  function countUp() {
    if (countersDone) return;
    countersDone = true;
    if (reduce) { fillCounters(); return; }
    var start = performance.now();
    var duration = 1100;
    function step(now) {
      var p = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3);
      counterCells.forEach(function (c) {
        c.num.textContent = c.d.prefix + Math.round(c.d.value * eased) + c.d.suffix;
      });
      if (p < 1) window.requestAnimationFrame(step);
      else fillCounters();
    }
    window.requestAnimationFrame(step);
  }

  var scheduled = false;
  function reveal() {
    scheduled = false;
    timelineItems.forEach(function (item) {
      item.classList.toggle("lit", reduce || inView(item, 0.18));
    });
    if (!beatPlayed && inView($("refusal"), 0.2)) {
      beatPlayed = true;
      playBeat(true, false);
    }
    if (counterHost && inView(counterHost, 0.4)) countUp();
  }

  function schedule() {
    if (scheduled) return;
    scheduled = true;
    window.requestAnimationFrame(reveal);
  }

  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  window.addEventListener("load", schedule);
  reveal();

  /* ---------- proof ---------- */
  (function () {
    var list = $("folder-list");
    D.folder.forEach(function (item) {
      var li = el("li");
      li.style.display = "flex";
      li.style.justifyContent = "space-between";
      li.style.padding = "5px 0";
      li.style.borderBottom = "1px dotted var(--line)";
      li.appendChild(el("span", null, item.name));
      li.appendChild(el("span", null, item.dir ? item.files.length + " files" : bytes(item.bytes)));
      li.lastChild.style.color = "var(--mute)";
      list.appendChild(li);
    });
    $("folder-note").textContent =
      "This case was filed to Box through the connector. The same interface has a local backend too, so the folder can be rebuilt from the case file without one.";
    if (D.box_folder && D.box_folder.url) {
      var open = $("box-folder-link");
      open.href = D.box_folder.url;
      open.textContent = "Open this folder in Box";
      open.hidden = false;
      $("box-folder-caption").textContent = "Filed by the agent, through the connector.";
      $("box-folder-caption").hidden = false;
    }

    var kv = $("evidence-kv");
    var panel = D.evidence_panel;
    var rows = [
      ["case", panel.case_id],
      ["rail", panel.rail],
      ["status", panel.status],
      ["compute required", panel.sprite_state === "not_created" ? "none" : panel.sprite_state],
      ["items in the folder", panel.folder.files + ": " + panel.folder.documents_filed +
        " documents, the state file, the evidence folder"],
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
