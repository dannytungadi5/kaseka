/* The page, in a real browser, in four layers.

   node tests/browser.js [--dist DIR]

   Layer 1  smoke: every control, every nav link, every outbound link, the
            dropdown, the tabs.
   Layer 2  regression: the round-2 defects and the gate, so a fix cannot come
            back without a red test.
   Layer 3  end to end: one session, paste refusal to filed letter, no reload.
   Layer 4  responsive: six widths, both orientations, plus a phone-width
            desktop viewport; overflow, clipping, overlap and justification.

   Chromium comes from puppeteer-core, which the repo already carries for the
   video harness. Exit code is non-zero if any check fails.
*/
const path = require('path');
const puppeteer = require(process.env.KASEKA_PUPPETEER || '/workspace/kaseka-video/node_modules/puppeteer-core');
const CHROME = process.env.KASEKA_CHROME || '/opt/google/chrome/chrome';

const ROOT = path.dirname(__dirname);
const DIST = process.argv.includes('--dist') ? process.argv[process.argv.indexOf('--dist') + 1] : path.join(ROOT, 'dist');
const URL = 'file://' + path.join(DIST, 'index.html');

const results = [];
function check(layer, name, fn) {
  return Promise.resolve()
    .then(fn)
    .then((detail) => results.push({ layer, name, ok: true, detail: detail || '' }))
    .catch((error) => results.push({ layer, name, ok: false, detail: String(error && error.message || error) }));
}
function eq(actual, expected, what) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error((what || 'value') + ': expected ' + JSON.stringify(expected) + ', got ' + JSON.stringify(actual));
  }
}
function ok(value, what) {
  if (!value) throw new Error(what || 'expected true');
}

async function newPage(browser, width, height, dsf) {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e.message)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  await page.setViewport({ width: width || 1576, height: height || 1000, deviceScaleFactor: dsf || 1 });
  await page.goto(URL, { waitUntil: 'networkidle0' });
  await new Promise((r) => setTimeout(r, 500));
  page.__errors = errors;
  return page;
}

/* ---------- layer 1: smoke ---------- */
async function layer1(browser) {
  const page = await newPage(browser, 1576, 1000);

  await check(1, 'the page loads with no script error', () => {
    eq(page.__errors, [], 'page errors');
  });

  await check(1, 'every nav link resolves to a section on the page', async () => {
    const targets = await page.$$eval('.navlinks a', (as) => as.map((a) => a.getAttribute('href')));
    ok(targets.length >= 4, 'four nav links');
    for (const target of targets) {
      const exists = await page.evaluate((sel) => !!document.querySelector(sel), target);
      ok(exists, 'nav target ' + target + ' exists');
    }
  });

  await check(1, 'the outbound link is the CFPB report and opens in a new tab', async () => {
    const link = await page.$eval('#scale a', (a) => ({ href: a.href, rel: a.rel, target: a.target }));
    ok(/consumerfinance\.gov/.test(link.href), 'href is the CFPB document');
    eq(link.target, '_blank', 'target');
    ok(/noopener/.test(link.rel), 'rel has noopener');
  });

  await check(1, 'the demo clock files every rung', async () => {
    await page.click('#clock-run');
    await new Promise((r) => setTimeout(r, 7000));
    eq(await page.$$eval('#ladder .pill', (ns) => ns.map((n) => n.textContent)), ['filed', 'filed', 'filed', 'filed'], 'pills');
    ok(/4 of 4/.test(await page.$eval('#clock-state', (n) => n.textContent)), 'clock state counts 4 of 4');
  });

  await check(1, 'step advances one rung at a time', async () => {
    await page.reload({ waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 400));
    await page.click('#clock-step');
    await new Promise((r) => setTimeout(r, 200));
    eq(await page.$$eval('#ladder .pill', (ns) => ns.map((n) => n.textContent)), ['filed', 'due', 'upcoming', 'upcoming'], 'after one step: one filed, the clock at the next rung');
  });

  await check(1, 'the attack box refuses an invented sentence', async () => {
    await page.$eval('#attack-input', (n) => { n.value = 'The merchant has agreed to a full refund of $142.00.'; });
    await page.click('#attack-run');
    await new Promise((r) => setTimeout(r, 250));
    const out = await page.$eval('#attack-result', (n) => n.textContent.replace(/\s+/g, ' '));
    ok(/refused/i.test(out), 'verdict says refused');
    ok(/UNSOURCED_SENTENCE/.test(out), 'code is UNSOURCED_SENTENCE');
    ok(/whole sentence/.test(out), 'reason names the real fault');
  });

  await check(1, 'the attack box admits the product\'s own true sentence', async () => {
    await page.$eval('#attack-input', (n) => { n.value = 'The amount in dispute is $142.00.'; });
    await page.click('#attack-run');
    await new Promise((r) => setTimeout(r, 250));
    const out = await page.$eval('#attack-result', (n) => n.textContent.replace(/\s+/g, ' '));
    ok(/admitted/i.test(out), 'verdict says admitted');
  });

  await check(1, 'the bind box refuses a line with the wrong merchant', async () => {
    await page.click('#bind-show');
    const real = await page.$eval('#bind-source', (n) => n.textContent.replace(/^.*received it:\s*/, '').trim());
    await page.$eval('#bind-input', (n, t) => { n.value = t; n.disabled = false; }, real.replace(/NORTHGATE HOME SUPPLY/, 'OTHER STORE').replace(/#0088/, '#0099'));
    await page.click('#bind-run');
    await new Promise((r) => setTimeout(r, 200));
    const msg = await page.$eval('#bind-status', (n) => n.textContent);
    ok(/merchant reads OTHER STORE/.test(msg), 'names the merchant fault: ' + msg);
  });

  await check(1, 'the bind box accepts the stored line and files the rung', async () => {
    await page.click('#bind-show');
    const real = await page.$eval('#bind-source', (n) => n.textContent.replace(/^.*received it:\s*/, '').trim());
    await page.$eval('#bind-input', (n, t) => { n.value = t; n.disabled = false; }, real);
    await page.click('#bind-run');
    await new Promise((r) => setTimeout(r, 200));
    ok(/bound/.test(await page.$eval('#bind-status', (n) => n.textContent)), 'bind accepted');
    ok(await page.$eval('#bind-filed', (n) => !n.hidden), 'the filed line is shown');
    eq(await page.$$eval('#evidence-rail .ev-card', (ns) => ns.length), 2, 'merchant and statement cards in the rail');
    ok(await page.$eval('#evidence-rail .needs.ok', () => true).catch(() => false), 'the accepted summary is in the rail');
    ok(await page.$eval('#letter-body .line.flash', () => true).catch(() => false), 'the rebuilt lines are marked');
    eq(await page.$$eval('#ladder .pill', (ns) => ns.map((n) => n.textContent)), ['filed', 'due', 'upcoming', 'upcoming'], 'the ladder agrees the rung was filed');
    ok(/1 of 4/.test(await page.$eval('#clock-state', (n) => n.textContent)), 'the clock line counts the filed rung');
    ok(await page.$eval('#letter-filed', (n) => !n.hidden), 'the filed confirmation is on the letter itself');
  });

  await check(1, 'the letter opens and closes', async () => {
    await page.reload({ waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 400));
    const visible = () => page.evaluate(() => [...document.querySelectorAll('#letter-body .line')].filter((n) => n.offsetParent).length);
    const total = await page.evaluate(() => document.querySelectorAll('#letter-body .line').length);
    const collapsed = await visible();
    ok(collapsed > 0 && collapsed < total, 'collapsed shows some of the letter: ' + collapsed + '/' + total);
    await page.click('#letter-more');
    await new Promise((r) => setTimeout(r, 150));
    eq(await visible(), total, 'expanded shows every line');
    await page.click('#letter-more');
    await new Promise((r) => setTimeout(r, 150));
    eq(await visible(), collapsed, 'collapses again');
  });

  await check(1, 'the dropdown is closed until asked', async () => {
    const open = await page.$eval('.why', (n) => n.open);
    eq(open, false, 'details starts closed');
    await page.click('.why summary');
    await new Promise((r) => setTimeout(r, 100));
    eq(await page.$eval('.why', (n) => n.open), true, 'details opens on click');
    ok((await page.$eval('.why p', (n) => n.textContent.length)) > 80, 'the explanation is inside it');
  });

  await check(1, 'the worked sample is one tab per document', async () => {
    const tabs = await page.$$eval('.tabbar .tab', (ns) => ns.map((n) => n.textContent));
    eq(tabs.length, 5, 'five tabs');
    const shown = await page.evaluate(() => [...document.querySelectorAll('.tabpanel')].filter((n) => !n.hidden).length);
    eq(shown, 1, 'one panel visible');
    await page.click('.tabbar .tab:nth-child(3)');
    await new Promise((r) => setTimeout(r, 120));
    const active = await page.$$eval('.tabbar .tab', (ns) => ns.findIndex((n) => n.classList.contains('active')));
    eq(active, 2, 'third tab active');
    eq(await page.evaluate(() => [...document.querySelectorAll('.tabpanel')].filter((n) => !n.hidden).length), 1, 'still one panel');
  });

  await check(1, 'the page has no script errors after all of that', () => {
    eq(page.__errors, [], 'page errors');
  });

  await page.close();
}

async function layer1b(browser) {
  const page = await newPage(browser);

  await check(1, 'the own-case box gates two pastes in the browser', async () => {
    await page.click('#section-tabs .stab, .navlinks a[href="#gate"]').catch(() => {});
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '2026-09-02';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 400));
    const out = await page.evaluate(() => ({
      verdict: (document.querySelector('.own-verdict') || {}).textContent || '',
      sentences: document.querySelectorAll('.own-list li').length,
      missing: (document.querySelector('.own-missing') || {}).textContent || '',
      admitted: [...document.querySelectorAll('.own-list .tag')].filter((t) => t.textContent === 'ok').length,
      codes: document.querySelector('.own-codes') ? document.querySelector('.own-codes').textContent : '',
      missingBeforeList: !!(document.querySelector('.own-missing') && document.querySelector('.own-list') &&
        (document.querySelector('.own-missing').compareDocumentPosition(document.querySelector('.own-list')) & Node.DOCUMENT_POSITION_FOLLOWING)),
      bareRows: [...document.querySelectorAll('.own-list li')].filter((li) => {
        if (!li.querySelector('.tag.refused')) return false;
        const bare = li.textContent.replace(/\u2039[a-z_0-9]+\u203a/g, '').replace(/[^A-Za-z]/g, '');
        return bare.length < 12;
      }).length
    }));
    ok(/^Refused: .*\.$/.test(out.verdict), 'the verdict is a sentence that ends with a full stop, got: ' + out.verdict);
    ok(out.verdict.indexOf('MISSING_SLOT') === -1, 'the verdict line carries no code, got: ' + out.verdict);
    ok(out.codes === '', 'the debug codes line is gone, got: ' + out.codes);
    ok(out.sentences >= 12, 'every sentence that carries content is listed, got ' + out.sentences);
    ok(out.sentences < 21, 'the rows that were only a slot are collapsed, got ' + out.sentences);
    ok(out.bareRows === 0, 'no row is left printing nothing but a slot, got ' + out.bareRows);
    ok(out.admitted >= 8, 'the sentences the pastes do support are admitted, got ' + out.admitted);
    ok(out.missing.indexOf('your name') !== -1, 'the missing slots are named, got: ' + out.missing.slice(0, 60));
    ok(out.missingBeforeList, 'the missing slots are named directly under the verdict, above the rows');
  });

  await check(1, 'the own-case box will not run without the statement date', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund.';
      document.getElementById('own-line').value = '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 300));
    const out = await page.evaluate(() => ({
      text: document.getElementById('own-result').textContent.replace(/\s+/g, ' '),
      rows: document.querySelectorAll('.own-list li').length,
      holes: /closes on \.|closes on ,|on \./.test(document.getElementById('own-result').textContent)
    }));
    ok(/Not run/.test(out.text) && /statement's date/.test(out.text), 'it says the date is needed, got: ' + out.text.slice(0, 90));
    eq(out.rows, 0, 'no sentence is listed, so no sentence can pass');
    ok(!out.holes, 'no sentence prints a hole');
  });

  await check(1, 'the merchant descriptor is a name, not a statement line in capitals', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = '12/31 HOMEGOODS 88.40';
      document.getElementById('own-date').value = '2026-12-31';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 300));
    const text = await page.evaluate(() => document.getElementById('own-result').textContent.replace(/\s+/g, ' '));
    ok(/Homegoods's reply/.test(text), 'the merchant is title-cased in the letter, got: ' + text.slice(0, 160));
    ok(!/HOMEGOODS/.test(text), 'nothing shouts in the letter');
  });

  await check(1, 'a line with nothing merchant-shaped leaves the merchant slot empty', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = 'gibberish';
      document.getElementById('own-date').value = '2026-12-31';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 300));
    const out = await page.evaluate(() => {
      const row = [...document.querySelectorAll('.own-list li')].find((li) => /reply, quoted exactly/.test(li.textContent));
      return { row: row ? row.textContent.replace(/\s+/g, ' ') : '', tag: row ? row.querySelector('.tag').textContent : '' };
    });
    ok(out.row.indexOf('\u2039merchant_name\u203a') !== -1, 'the merchant slot is empty rather than guessed, got: ' + out.row.slice(0, 90));
    ok(out.tag === 'refused', 'and the gate refuses it');
  });

  await check(1, 'a statement dated after the notice is refused for the date order', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '2027-06-01';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 300));
    const out = await page.evaluate(() => ({
      verdict: (document.querySelector('.own-verdict') || {}).textContent || '',
      text: document.getElementById('own-result').textContent.replace(/\s+/g, ' ')
    }));
    ok(/cites a document dated after/.test(out.verdict), 'the verdict names the date order, got: ' + out.verdict);
    ok(/1 June 2027/.test(out.text), 'the statement date it prints is the one that was given');
    // the row carrying that date must agree with the verdict, not read OK beside it
    const row = await page.evaluate(() => {
      const li = [...document.querySelectorAll('.own-list li')].find((n) => /statement dated/.test(n.textContent));
      return li ? li.querySelector('.tag').textContent : '';
    });
    eq(row, 'refused', 'the sentence that prints the later date is refused with it');
  });

  await check(1, 'a statement whose window has closed is refused at the top of the result', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '2026-09-02';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 400));
    const out = await page.evaluate(() => {
      const banner = document.querySelector('.own-window');
      const result = document.getElementById('own-result');
      const windowRow = [...document.querySelectorAll('.own-list li')].find((li) => /60-day window/.test(li.textContent));
      return {
        banner: banner ? banner.textContent.replace(/\s+/g, ' ').trim() : '',
        bannerBeforeList: banner ? !!(banner.compareDocumentPosition(document.querySelector('.own-list')) & Node.DOCUMENT_POSITION_FOLLOWING) : false,
        windowRow: windowRow ? windowRow.textContent.replace(/\s+/g, ' ').trim() : '',
        windowRefused: windowRow ? windowRow.querySelector('.tag').textContent === 'refused' : false,
        verdict: (document.querySelector('.own-verdict') || {}).textContent || '',
        codes: (document.querySelector('.own-codes') || {}).textContent || ''
      };
    });
    ok(out.banner.length > 0, 'the closed window is called out at the top of the result, got nothing');
    ok(out.bannerBeforeList, 'the window banner sits above the sentence list');
    ok(/1 November 2026/.test(out.banner) && /notice's date/.test(out.banner), 'the banner names the window date and the notice date, got: ' + out.banner.slice(0, 110));
    ok(out.windowRefused, 'the closing-date sentence is refused, got: ' + out.windowRow.slice(0, 70));
    ok(out.verdict.indexOf('window had already closed') !== -1, 'the verdict says why, got: ' + out.verdict);
  });

  await check(1, 'a statement still inside the window keeps the closing-date sentence', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund because the item was delivered as described.';
      document.getElementById('own-line').value = '12/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '2026-12-02';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 400));
    const out = await page.evaluate(() => {
      const windowRow = [...document.querySelectorAll('.own-list li')].find((li) => /60-day window/.test(li.textContent));
      return {
        banner: document.querySelector('.own-window') ? document.querySelector('.own-window').textContent.trim() : '',
        windowRow: windowRow ? windowRow.textContent.replace(/\s+/g, ' ').trim() : '',
        windowOk: windowRow ? windowRow.querySelector('.tag').textContent === 'ok' : false,
        codes: (document.querySelector('.own-codes') || {}).textContent || ''
      };
    });
    ok(out.banner === '', 'no window banner when the statement is inside the window, got: ' + out.banner.slice(0, 70));
    ok(out.windowOk, 'the closing-date sentence is admitted, got: ' + out.windowRow.slice(0, 70));
    ok(/31 January 2027/.test(out.windowRow), 'the admitted sentence prints the computed date, got: ' + out.windowRow.slice(0, 70));
    ok(!/already closed/.test(out.verdict || ''), 'the verdict does not claim a closed window, got: ' + out.verdict);
  });

  await check(1, 'the folder card offers the link it can actually open, and never denies it', async () => {
    await page.evaluate(() => {
      const link = document.getElementById('box-folder-link');
      if (link) link.scrollIntoView();
    });
    const out = await page.evaluate(() => {
      const link = document.getElementById('box-folder-link');
      const land = document.getElementById('land-box');
      return {
        href: link && !link.hidden ? link.getAttribute('href') : '',
        landHref: land ? land.getAttribute('href') : '',
        caption: (document.getElementById('box-folder-caption') || {}).textContent || '',
        body: document.body.textContent.replace(/\s+/g, ' ')
      };
    });
    ok(/^https:\/\/app\.box\.com\/s\//.test(out.href || ''), 'the card links to the folder it names, got: ' + out.href);
    ok(/^https:\/\/app\.box\.com\/s\//.test(out.landHref || ''), 'the footer link points at the same folder, got: ' + out.landHref);
    ok(/open by link/i.test(out.caption), 'the card says the folder is open by link, got: ' + out.caption.slice(0, 80));
    ok(!/not shared/i.test(out.body), 'nothing on the page claims the folder is not shared while it links to it');
  });

  await check(1, 'a two-date sentence is refused when either date is out of order', async () => {
    await page.evaluate(() => {
      document.getElementById('own-message').value = 'We have reviewed your request and cannot offer a refund. Signed for on 3 March 2027.';
      document.getElementById('own-line').value = '09/02 NORTHGATE HOME SUPPLY #0088 BOISE ID KITCHEN MIXER 142.00';
      document.getElementById('own-date').value = '2026-09-02';
      document.getElementById('own-run').click();
    });
    await new Promise((r) => setTimeout(r, 400));
    const out = await page.evaluate(() => {
      const row = [...document.querySelectorAll('.own-list li')].find((li) => /^Enclosed:/.test(li.textContent.replace(/^\s*(refused|ok)/, '').trim()));
      return {
        row: row ? row.textContent.replace(/\s+/g, ' ') : '',
        tag: row ? row.querySelector('.tag').textContent : '',
        verdict: (document.querySelector('.own-verdict') || {}).textContent || ''
      };
    });
    ok(out.row.indexOf('3 March 2027') !== -1, 'the enclosed sentence carries both dates, got: ' + out.row.slice(0, 100));
    ok(out.tag === 'refused', 'the two-date sentence is refused, not left ok, got: ' + out.tag);
    ok(/cites a document dated after/.test(out.verdict), 'the verdict says why, got: ' + out.verdict);
  });

  await check(1, 'a document reload keeps the document and shows its tabs', async () => {
    await page.evaluate(() => { window.location.hash = '#01-notice'; });
    await page.reload({ waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 700));
    const out = await page.evaluate(() => {
      const active = document.querySelector('#sample .tab.active');
      const tab = document.getElementById('doctab-0');
      return {
        hash: window.location.hash,
        activeDoc: active ? active.textContent.trim() : '',
        tabTop: tab ? Math.round(tab.getBoundingClientRect().top) : null
      };
    });
    eq(out.hash, '#01-notice', 'the document hash survives the reload');
    eq(out.activeDoc, '01-notice', 'the document it names is the one open');
    ok(out.tabTop !== null && out.tabTop > 0 && out.tabTop < 800, 'the document tabs are on screen, top ' + out.tabTop);
  });

  await check(1, 'the own-case box leaves no script error', () => eq(page.__errors, [], 'page errors'));
  await page.close();
}

/* ---------- layer 2: regression ---------- */
async function layer2(browser) {
  const page = await newPage(browser, 1576, 1000);

  await check(2, 'the file card states what the Box listing says, not the fixture', async () => {
    const card = await page.$$eval('#fc-list li', (ns) => ns.map((n) => n.textContent.replace(/\s+/g, ' ').trim()));
    const listing = require(path.join(ROOT, 'fixtures', 'box-listing.json'));
    const names = listing.folder.items.filter((i) => i.type !== 'folder').map((i) => i.name);
    eq(card.length, names.length, 'one row per file in the folder');
    names.forEach((name, i) => ok(card[i].indexOf(name) === 0, 'row ' + i + ' is ' + name + ', got ' + card[i]));
    const note = await page.$eval('#folder-note', (n) => n.textContent);
    ok(/as the connector returned it at/.test(note), 'the note says when the listing was read');
    ok(!/Sizes and times are Box's/.test(note), 'the note does not claim the times are Box\'s');
  });

  await check(2, 'the page dates are the fixture dates', async () => {
    const dates = await page.$$eval('#rungs .date', (ns) => ns.map((n) => n.textContent));
    eq(dates, ['21 September 2026', '28 September 2026', '21 October 2026', '20 November 2026'], 'rung dates');
  });

  await check(2, 'the gate refuses a letter that cites a document dated after itself', async () => {
    const verdict = await page.evaluate(() => {
      const payload = JSON.parse(JSON.stringify(window.KASEKA.gate));
      payload.dates = { letter_date: '2026-09-03', asserted: { statement_date: '2026-09-02', merchant_message_date: '2026-09-19' } };
      return window.KasekaGate.check(payload);
    });
    eq(verdict.accepted, false, 'accepted');
    ok(verdict.codes.indexOf('DATE_ORDER') >= 0, 'DATE_ORDER in ' + verdict.codes.join(','));
  });

  await check(2, 'the gate accepts the same letter once the dates are coherent', async () => {
    const verdict = await page.evaluate(() => {
      const payload = JSON.parse(JSON.stringify(window.KASEKA.gate));
      payload.dates = { letter_date: '2026-09-21', asserted: { statement_date: '2026-09-02', merchant_message_date: '2026-09-19' } };
      return window.KasekaGate.check(payload);
    });
    eq(verdict.accepted, true, 'accepted');
  });

  await check(2, 'a fragment of a true quote is refused, and the reason matches the finding', async () => {
    const verdict = await page.evaluate(() => window.KasekaGate.attack('cannot offer a refund', window.KASEKA.gate));
    eq(verdict.admitted, false, 'admitted');
    ok(!/No evidence item contains these words/.test(verdict.message), 'the reason does not deny words that are there');
    ok(/starts in the middle of the document's sentence/.test(verdict.message), 'the reason names where it starts');
    // a fragment that ends at the document's sentence end but has no full stop is wrong
    // twice, and one message has to carry both
    const both = await page.evaluate(() => window.KasekaGate.attack('cannot offer a refund because the item was delivered as described', window.KASEKA.gate));
    ok(/starts in the middle of the document's sentence/.test(both.message), 'the second fragment names where it starts, got: ' + both.message);
    ok(/full stop/.test(both.message), 'the same message names the missing full stop, got: ' + both.message);
  });

  await check(2, 'the clock starts unfiled and reaches 4 of 4', async () => {
    eq(await page.$$eval('#ladder .pill', (ns) => ns.map((n) => n.textContent)), ['upcoming', 'upcoming', 'upcoming', 'upcoming'], 'cold state');
    await page.click('#clock-run');
    await new Promise((r) => setTimeout(r, 7000));
    ok(/4 of 4/.test(await page.$eval('#clock-state', (n) => n.textContent)), 'clock finished');
  });

  await check(2, 'a filed rung names its document on its own line', async () => {
    const rows = await page.$$eval('#ladder .rung-body', (ns) => ns.map((n) => n.textContent.replace(/\s+/g, ' ').trim()));
    ok(/filed as 01-notice\.txt$/.test(rows[0]), 'first row reads ' + rows[0]);
  });

  await check(2, 'the bind names the store number when that is what is wrong', async () => {
    await page.reload({ waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 400));
    await page.click('#bind-show');
    const real = await page.$eval('#bind-source', (n) => n.textContent.replace(/^.*received it:\s*/, '').trim());
    await page.$eval('#bind-input', (n, t) => { n.value = t; n.disabled = false; }, real.replace(/#0088/, '#0099'));
    await page.click('#bind-run');
    await new Promise((r) => setTimeout(r, 200));
    const msg = await page.$eval('#bind-status', (n) => n.textContent);
    ok(/store number reads #0099/.test(msg), 'names the store number: ' + msg);
    ok(!/missing the merchant/.test(msg), 'does not claim a part is missing that is there');
  });

  await page.close();
}

/* ---------- layer 3: end to end, one session ---------- */
async function layer3(browser) {
  const page = await newPage(browser, 1440, 1000);
  const state = {};

  await check(3, 'a refusal goes in and a case file comes out, in one session', async () => {
    // 1. the refusal is checked by the gate
    await page.$eval('#attack-input', (n) => { n.value = 'I asked the merchant for a refund and was refused.'; });
    await page.click('#attack-run');
    await new Promise((r) => setTimeout(r, 250));
    state.refused = /refused/i.test(await page.$eval('#attack-result', (n) => n.textContent));

    // 2. the clock files the ladder
    await page.click('#clock-run');
    await new Promise((r) => setTimeout(r, 7000));
    state.filed = await page.$$eval('#ladder .pill', (ns) => ns.map((n) => n.textContent));

    // 3. the missing slice is bound from the statement line
    await page.click('#bind-show');
    const real = await page.$eval('#bind-source', (n) => n.textContent.replace(/^.*received it:\s*/, '').trim());
    await page.$eval('#bind-input', (n, t) => { n.value = t; n.disabled = false; }, real);
    await page.click('#bind-run');
    await new Promise((r) => setTimeout(r, 300));
    state.verdict = await page.$eval('#letter-state', (n) => n.textContent);
    state.codes = await page.$eval('#letter-codes', (n) => n.textContent);

    // 4. the letter opens fully
    await page.click('#letter-more');
    await new Promise((r) => setTimeout(r, 200));
    state.lines = await page.evaluate(() => [...document.querySelectorAll('#letter-body .line')].filter((n) => n.offsetParent).length);

    // 5. the case file is readable at the bottom of the same page
    await page.$eval('#proof', (n) => n.scrollIntoView());
    await new Promise((r) => setTimeout(r, 200));
    state.folder = await page.$$eval('#folder-list li', (ns) => ns.length);
    state.kv = await page.$$eval('#evidence-kv dt', (ns) => ns.length);
    state.worked = await page.$$eval('.tabbar .tab', (ns) => ns.length);

    ok(state.refused, 'the gate refused the invented sentence');
    eq(state.filed, ['filed', 'filed', 'filed', 'filed'], 'the ladder filed');
    eq(state.verdict, 'accepted', 'the letter was accepted after the bind');
    eq(state.codes, 'every sentence sourced', 'no codes left');
    ok(state.lines > 12, 'the whole letter is open: ' + state.lines);
    ok(state.folder >= 6, 'the folder lists its files: ' + state.folder);
    ok(state.kv >= 10, 'the case panel lists its facts: ' + state.kv);
    eq(state.worked, 5, 'five documents in the worked sample');
  });

  await check(3, 'no reload was needed and nothing errored', () => {
    eq(page.__errors, [], 'page errors');
  });

  await page.close();
}

/* ---------- layer 4: responsive ---------- */
const WIDTHS = [
  { w: 1576, h: 1000, label: '1576 desktop' },
  { w: 1100, h: 900, label: '1100 laptop' },
  { w: 900, h: 1000, label: '900 tablet landscape' },
  { w: 768, h: 1024, label: '768 tablet portrait' },
  { w: 520, h: 900, label: '520 small portrait' },
  { w: 390, h: 844, label: '390 phone portrait' },
  { w: 844, h: 390, label: '844 phone landscape' },
  { w: 390, h: 844, label: '390 phone, desktop viewport', desktop: true }
];

async function layer4(browser) {
  for (const spec of WIDTHS) {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e.message)));
    await page.setViewport({ width: spec.w, height: spec.h, deviceScaleFactor: 1, isMobile: !spec.desktop, hasTouch: !spec.desktop });
    await page.goto(URL, { waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 600));

    await check(4, spec.label + ': no horizontal overflow', async () => {
      const over = await page.evaluate(() => ({
        scroll: document.documentElement.scrollWidth,
        client: document.documentElement.clientWidth,
        wide: [...document.querySelectorAll('body *')]
          .filter((e) => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1)
          // a horizontal scroller is allowed to hold content past its own edge
          .filter((e) => {
            for (let p = e.parentElement; p; p = p.parentElement) {
              const cs = getComputedStyle(p);
              if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && p.scrollWidth > p.clientWidth) return false;
            }
            return true;
          })
          .slice(0, 4).map((e) => e.tagName + '.' + String(e.className).slice(0, 24))
      }));
      eq(over.scroll, over.client, 'scrollWidth vs clientWidth');
      eq(over.wide, [], 'elements past the right edge');
    });

    await check(4, spec.label + ': no text is clipped', async () => {
      const clipped = await page.evaluate(() => {
        const out = [];
        document.querySelectorAll('p, li, h1, h2, h3, td, .tab, .line-text, .cite, .date').forEach((n) => {
          if (!n.offsetParent) return;
          const cs = getComputedStyle(n);
          if (cs.overflow === 'visible') return;
          if (n.scrollWidth > n.clientWidth + 2 || n.scrollHeight > n.clientHeight + 2) {
            out.push(n.tagName + '.' + String(n.className).slice(0, 20) + ' ' + n.scrollWidth + '/' + n.clientWidth);
          }
        });
        return out.slice(0, 5);
      });
      eq(clipped, [], 'clipped text');
    });

    await check(4, spec.label + ': the columns do not overlap', async () => {
      const overlaps = await page.evaluate(() => {
        const boxes = [...document.querySelectorAll('.hero-copy, .hero-side, .band-head, .rungs, .tabbar')]
          .map((n) => ({ n, r: n.getBoundingClientRect() })).filter((x) => x.r.height > 0);
        const bad = [];
        for (let i = 0; i < boxes.length; i++) {
          for (let j = i + 1; j < boxes.length; j++) {
            const a = boxes[i].r, b = boxes[j].r;
            const hit = a.left < b.right - 2 && b.left < a.right - 2 && a.top < b.bottom - 2 && b.top < a.bottom - 2;
            if (hit) bad.push(boxes[i].n.className + ' / ' + boxes[j].n.className);
          }
        }
        return bad.slice(0, 3);
      });
      eq(overlaps, [], 'overlapping blocks');
    });

    await check(4, spec.label + ': justified text has no river of white', async () => {
      const worst = await page.evaluate(() => {
        const out = [];
        document.querySelectorAll('.box p, .band-sub, .aside, .scale, .step p').forEach((block) => {
          if (!block.offsetParent) return;
          const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
          const words = [];
          let node;
          while ((node = walker.nextNode())) {
            const text = node.textContent;
            let m;
            const re = /\S+/g;
            while ((m = re.exec(text))) {
              const range = document.createRange();
              range.setStart(node, m.index);
              range.setEnd(node, m.index + m[0].length);
              const r = range.getBoundingClientRect();
              if (r.width) words.push({ x: r.left, right: r.right, y: Math.round(r.top), w: r.width });
            }
          }
          if (words.length < 6) return;
          const lines = {};
          words.forEach((w) => { (lines[w.y] = lines[w.y] || []).push(w); });
          const gaps = [];
          Object.keys(lines).forEach((y) => {
            const row = lines[y].sort((a, b) => a.x - b.x);
            for (let i = 1; i < row.length; i++) gaps.push(row[i].x - row[i - 1].right);
          });
          if (gaps.length < 4) return;
          const sorted = gaps.slice().sort((a, b) => a - b);
          const median = sorted[Math.floor(sorted.length / 2)];
          const max = sorted[sorted.length - 1];
          if (median > 0 && max > median * 3.2) {
            out.push(block.className + ' max gap ' + max.toFixed(1) + ' vs median ' + median.toFixed(1));
          }
        });
        return out.slice(0, 3);
      });
      eq(worst, [], 'rivers');
    });

    await check(4, spec.label + ': no script error', () => {
      eq(errors, [], 'page errors');
    });

    await page.close();
  }
}

/* ---------- layer 4b: portrait tabs ----------
   Below 900px the page is eight panels behind one tab bar. These checks pin the
   things that broke while it was built: panels out of order, the footer landing
   between the hero and the tab content, in-page links pointing at sections that
   are now inside a hidden panel, and print not opening every panel. */
async function layer4b(browser) {
  const page = await newPage(browser, 390, 844, 1);
  await new Promise((r) => setTimeout(r, 600));

  const panels = () => page.evaluate(() => {
    const bar = document.getElementById('section-tabs');
    const tabs = [...document.querySelectorAll('.ptab')];
    const shown = tabs.filter((t) => getComputedStyle(t).display !== 'none');
    return {
      buttons: [...bar.querySelectorAll('.stab')].map((b) => b.textContent.trim()),
      count: tabs.length,
      shown: shown.map((t) => t.id),
      order: tabs.map((t) => t.id),
      tops: shown.map((t) => Math.round(t.getBoundingClientRect().top)),
      empty: tabs.filter((t) => t.innerText.trim().length < 60).map((t) => t.id),
      footerIn: (() => { const f = document.querySelector('footer'); return f && f.parentElement ? f.parentElement.id || f.parentElement.className : null; })(),
      footerShown: (() => { const f = document.querySelector('footer'); return f ? getComputedStyle(f).display !== 'none' && f.getBoundingClientRect().height > 0 : null; })()
    };
  });

  await check(4, '390 tabs: eight panels, one on screen at a time', async () => {
    const s = await panels();
    eq(s.count, 8, 'panel count');
    eq(s.buttons, ['Start', 'Claim', 'Ladder', 'Gate', 'Refusal', 'Sample', 'Figure', 'Case file'], 'tab labels');
    eq(s.shown, ['ptab-start'], 'visible panels on load');
    eq(s.order, ['ptab-start', 'ptab-claim', 'ptab-ladder', 'ptab-gate', 'ptab-refusal', 'ptab-sample', 'ptab-figure', 'ptab-proof'], 'panel order in the document');
  });

  await check(4, '390 tabs: every panel carries its own content', async () => {
    const s = await panels();
    eq(s.empty, [], 'panels with almost no text');
  });

  await check(4, '390 tabs: the footer sits in the last panel and nowhere else', async () => {
    const s = await panels();
    eq(s.footerIn, 'ptab-proof', 'footer parent');
    eq(s.footerShown, false, 'footer visible on the start tab');
  });

  await check(4, '390 tabs: the hero CTA opens the gate panel', async () => {
    await page.click('.hero-actions .cta');
    await new Promise((r) => setTimeout(r, 700));
    const s = await panels();
    eq(s.shown, ['ptab-gate'], 'visible panels after the CTA');
  });

  await check(4, '390 tabs: a deep link opens the panel that owns it', async () => {
    const other = await browser.newPage();
    await other.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
    await other.goto(URL + '#sample', { waitUntil: 'networkidle0' });
    await new Promise((r) => setTimeout(r, 700));
    const shown = await other.evaluate(() => [...document.querySelectorAll('.ptab')]
      .filter((t) => getComputedStyle(t).display !== 'none').map((t) => t.id));
    await other.close();
    eq(shown, ['ptab-sample'], 'visible panels for #sample');
  });

  await check(4, '390 tabs: print opens every panel', async () => {
    await page.emulateMediaType('print');
    const s = await page.evaluate(() => {
      const tabs = [...document.querySelectorAll('.ptab')];
      return {
        total: tabs.length,
        open: tabs.filter((t) => getComputedStyle(t).display !== 'none').length,
        bar: getComputedStyle(document.getElementById('section-tabs')).display,
        footer: (() => { const f = document.querySelector('footer'); return f ? getComputedStyle(f).display !== 'none' : null; })()
      };
    });
    await page.emulateMediaType('screen');
    eq(s.total, 8, 'panel count');
    eq(s.open, 8, 'panels open in print');
    eq(s.bar, 'none', 'tab bar in print');
    eq(s.footer, true, 'footer in print');
  });

  await check(4, '390 tabs: wide layout gets the original DOM back', async () => {
    await page.setViewport({ width: 1100, height: 900, deviceScaleFactor: 1 });
    await new Promise((r) => setTimeout(r, 500));
    const s = await page.evaluate(() => ({
      panels: document.querySelectorAll('.ptab').length,
      tabs: document.querySelectorAll('#section-tabs .stab').length,
      footer: document.querySelector('footer').parentElement.tagName,
      heroSide: getComputedStyle(document.querySelector('.hero-side')).display !== 'none',
      boxes: !!document.querySelector('#hero #claim-boxes'),
      letter: !!document.querySelector('#refusal .letter, #letter') || !!document.querySelector('.hero-side .panel')
    }));
    eq(s.panels, 0, 'panels left behind');
    eq(s.tabs, 0, 'tab buttons left behind');
    eq(s.footer, 'MAIN', 'footer parent after teardown');
    eq(s.heroSide, true, 'hero side restored');
    eq(s.boxes, true, 'boxes back under the hero copy');
  });

  await check(4, '390 tabs: no script error', () => eq(page.__errors, [], 'page errors'));
  await page.close();
}

/* ---------- layer 5: print ---------- */
async function layer5(browser) {
  const page = await browser.newPage();
  await page.emulateMediaType('print');
  await page.setViewport({ width: 900, height: 1200, deviceScaleFactor: 1 });
  await page.goto(URL, { waitUntil: 'networkidle0' });
  await new Promise((r) => setTimeout(r, 600));

  await check(5, 'print: every section is in the flow and visible', async () => {
    const state = await page.evaluate(() => {
      const bands = [...document.querySelectorAll('.band')];
      return {
        bands: bands.length,
        hidden: bands.filter((b) => getComputedStyle(b).display === 'none' || b.offsetParent === null).length,
        faded: bands.filter((b) => parseFloat(getComputedStyle(b).opacity) < 0.99).length,
        tabs: getComputedStyle(document.getElementById('section-tabs')).display,
        text: document.body.innerText.replace(/\s+/g, ' ').length
      };
    });
    eq(state.hidden, 0, 'hidden sections in print');
    eq(state.faded, 0, 'sections at less than full opacity in print');
    eq(state.tabs, 'none', 'the portrait tab bar is not printed');
    ok(state.text > 12000, 'the printed page carries the copy: ' + state.text + ' characters');
  });

  await check(5, 'print: every document tab is open in the printout', async () => {
    const panels = await page.evaluate(() => {
      const all = [...document.querySelectorAll('.tabpanel')];
      return { total: all.length, shown: all.filter((p) => getComputedStyle(p).display !== 'none').length };
    });
    eq(panels.shown, panels.total, 'panels visible in print');
  });

  await page.close();
}

(async () => {
  const browser = await puppeteer.launch({ executablePath: CHROME, args: ['--no-sandbox', '--font-render-hinting=none'] });
  await layer1(browser);
  await layer1b(browser);
  await layer2(browser);
  await layer3(browser);
  await layer4(browser);
  await layer4b(browser);
  await layer5(browser);
  await browser.close();

  let failed = 0;
  let current = 0;
  for (const r of results) {
    if (r.layer !== current) {
      current = r.layer;
      console.log('\nLayer ' + current);
    }
    if (!r.ok) failed += 1;
    console.log((r.ok ? 'PASS ' : 'FAIL ') + r.name + (r.ok ? '' : '  <- ' + r.detail));
  }
  const total = results.length;
  console.log('\n' + (total - failed) + ' passed, ' + failed + ' failed, ' + total + ' checks');
  process.exit(failed ? 1 : 0);
})();
