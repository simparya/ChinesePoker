'use strict';
// Run the shipped page's real handlers without a browser, network or packages.
const {before, test} = require('node:test');
const assert = require('node:assert/strict');
const {promisify} = require('node:util');
const {execFile} = require('node:child_process');
const path = require('node:path');
const vm = require('node:vm');
let page;
before(async () => {
  const python = process.platform === 'win32' ? 'python' : 'python3';
  const {stdout} = await promisify(execFile)(python,
    ['-I', path.join(__dirname, '../public_page.py')], {encoding: 'utf8', timeout: 10000});
  page = JSON.parse(stdout);
});

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase(); this.children = []; this.attributes = {};
    this.disabled = false; this.hidden = false; this.value = 'Medium';
    this.className = ''; this.textContent = ''; this.innerHTML = '';
    this.classList = {add: name => { this.className += ` ${name}`; }};
  }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  scrollIntoView() {}
  focus() { this.focused = true; }
  showModal() { this.open = true; }
  click() { if (!this.disabled && this.onclick) return this.onclick(); }
}

function dealt(offset = 0) {
  // Identical faces in distinct physical decks must survive all history actions.
  const ids = [0, 52, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map(id => id + offset);
  const cards = ids.map(id => ({id, label: `${'23456789TJQKA'[Math.floor(id % 52 / 4)]}${'cdhs'[id % 4]}-${id < 52 ? 'A' : 'B'}`}));
  return {token: `round-${offset}`, difficulty: 'Medium', rules: {five_of_a_kind: 'highest', duplicate_faces: 'allow', equal_rows_legal: true}, rows: [cards.slice(0, 3), cards.slice(3, 8), cards.slice(8)]};
}

function harness() {
  const elements = Object.fromEntries(Object.entries(page.controls).map(([id, state]) =>
    [id, Object.assign(new Element(), state)]));
  assert.ok(elements.undo, 'Undo control must exist in the shipped page');
  assert.ok(elements.reset, 'Reset control must exist in the shipped page');
  const queue = [], calls = [];
  let confirmation = true;
  const context = vm.createContext({
    document: {
      getElementById: id => { assert.ok(elements[id], `Missing element ${id}`); return elements[id]; },
      createElement: tag => new Element(tag),
    },
    confirm: () => confirmation,
    fetch: async (url, options) => {
      calls.push({url, body: JSON.parse(options.body)});
      assert.ok(queue.length, 'Unexpected network request');
      const next = queue.shift();
      return typeof next === 'function' ? next() : next;
    },
    console,
  });
  vm.runInContext(page.script, context, {filename: 'public_web/index.html'});
  const reply = (data, ok = true) => queue.push({ok, json: async () => data});
  return {
    elements, calls, reply, queue,
    confirm(value) { confirmation = value; },
    async deal(data = dealt()) { reply(data); await elements.deal.click(); },
    card(row, index) { return elements.rows.children[row * 2 + 1].children[index]; },
    ids() { return [0, 1, 2].map(row => elements.rows.children[row * 2 + 1].children.map(card => card.attributes['aria-label'])); },
    swap(a = [0, 0], b = [1, 0]) { this.card(...a).click(); this.card(...b).click(); },
  };
}

function revealed() {
  const player = name => ({name, categories: ['high card', 'pair', 'trips'], rows: dealt().rows});
  return {score: {comparisons: [[true, false, true]], ties: [[false, false, false]], dealer_wins: 2},
    players: [player('AI dealer'), player('You')]};
}

test('history controls start disabled and a fresh deal has no history', async () => {
  const h = harness();
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
  await h.deal();
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
});

test('undo restores cross-row and within-row swaps in reverse order', async () => {
  const h = harness(); await h.deal();
  const original = h.ids();
  h.swap(); const first = h.ids();
  assert.notDeepEqual(first, original);
  h.swap([1, 1], [1, 2]);
  assert.notDeepEqual(h.ids(), first);
  h.elements.undo.click(); assert.deepEqual(h.ids(), first);
  h.elements.undo.click(); assert.deepEqual(h.ids(), original);
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
  assert.equal(h.calls.length, 1, 'Local arrangement controls never send a request');
});

test('same-card selection does not create an undo step and clears selection', async () => {
  const h = harness(); await h.deal(); const original = h.ids();
  h.card(0, 0).click(); h.card(0, 0).click();
  assert.deepEqual(h.ids(), original);
  assert.equal(h.elements.undo.disabled, true);
  assert.ok(!h.card(0, 0).className.includes('selected'));
});

test('physical copies are distinguished and submission receives restored IDs', async () => {
  const h = harness(); await h.deal();
  const original = h.ids();
  h.swap([0, 0], [0, 1]);
  assert.notDeepEqual(h.ids(), original, 'A/B copies of the same face are separate cards');
  assert.equal(h.elements.reset.disabled, false);
  h.elements.undo.click();
  h.reply({error: 'Keep arranging'}, false); await h.elements.submit.click();
  assert.deepEqual(h.calls[1].body.rows, dealt().rows.map(row => row.map(card => card.id)));
  assert.equal(h.calls[1].body.token, 'round-0');
});

test('reset restores the dealt layout and can itself be undone', async () => {
  const h = harness(); await h.deal(); const original = h.ids();
  h.swap(); h.swap([1, 1], [2, 1]); const changed = h.ids();
  h.card(0, 2).click(); h.elements.reset.click();
  assert.deepEqual(h.ids(), original);
  assert.equal(h.elements.reset.disabled, true);
  assert.equal(h.elements.undo.disabled, false);
  assert.ok(!h.card(0, 2).className.includes('selected'));
  h.elements.reset.click(); // Disabled reset must not add a no-op snapshot.
  h.elements.undo.click(); assert.deepEqual(h.ids(), changed);
  h.elements.undo.click(); h.elements.undo.click();
  assert.deepEqual(h.ids(), original);
  assert.equal(h.elements.undo.disabled, true);
});

test('new rounds clear history and replace the reset target', async () => {
  const h = harness(); await h.deal(); h.swap();
  await h.deal(dealt(13)); const second = h.ids();
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
  h.swap(); h.elements.reset.click(); assert.deepEqual(h.ids(), second);
  h.elements.undo.click(); assert.notDeepEqual(h.ids(), second);
});

test('cancelled and failed new deals retain the old layout and history', async () => {
  const h = harness(); await h.deal(); const original = h.ids(); h.swap(); const changed = h.ids();
  h.confirm(false); await h.elements.deal.click();
  assert.equal(h.calls.length, 1);
  assert.deepEqual(h.ids(), changed);
  h.confirm(true); h.reply({error: 'Try again'}, false); await h.elements.deal.click();
  assert.deepEqual(h.ids(), changed);
  assert.equal(h.elements.undo.disabled, false);
  h.elements.undo.click(); assert.deepEqual(h.ids(), original);
});

test('pending requests lock arrangement controls and failed submission restores them', async () => {
  const h = harness(); await h.deal(); h.swap(); const changed = h.ids();
  let finish;
  h.queue.push(() => new Promise(resolve => { finish = resolve; }));
  const pending = h.elements.submit.click();
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
  h.elements.undo.click(); h.elements.reset.click(); h.swap();
  assert.deepEqual(h.ids(), changed);
  finish({ok: false, json: async () => ({error: 'Arrangement is invalid'})});
  await pending;
  assert.equal(h.elements.undo.disabled, false);
  assert.equal(h.elements.reset.disabled, false);
  h.elements.undo.click(); assert.equal(h.elements.undo.disabled, true);
});

test('successful reveal disables history controls and freezes player cards', async () => {
  const h = harness(); await h.deal(); h.swap(); const changed = h.ids();
  h.reply(revealed()); await h.elements.submit.click();
  assert.equal(h.elements.submit.hidden, true);
  assert.equal(h.elements.undo.disabled, true);
  assert.equal(h.elements.reset.disabled, true);
  h.elements.undo.click(); h.elements.reset.click(); h.swap();
  assert.deepEqual(h.ids(), changed);
  assert.equal(h.calls.length, 2);
});

test('history is bounded to the last 100 edits without corrupting card identities', async () => {
  const h = harness(); await h.deal(); const original = h.ids();
  for (let i = 0; i < 101; i++) h.swap();
  const afterFirst = h.ids();
  for (let i = 0; i < 100; i++) { assert.equal(h.elements.undo.disabled, false); h.elements.undo.click(); }
  assert.equal(h.elements.undo.disabled, true);
  assert.deepEqual(h.ids(), afterFirst);
  assert.notDeepEqual(h.ids(), original);
  h.elements.reset.click(); assert.deepEqual(h.ids(), original);
});


test('swapping after a reset never mutates the original reset target', async () => {
  const h = harness(); await h.deal(); const original = h.ids();
  h.swap(); h.elements.reset.click();
  h.swap([0, 1], [2, 3]); h.elements.reset.click();
  assert.deepEqual(h.ids(), original);
});

test('stale event handlers cannot change a pending or revealed layout', async () => {
  const h = harness(); await h.deal(); h.swap(); const changed = h.ids();
  const staleCardHandler = h.card(0, 1).onclick;
  const otherStaleCardHandler = h.card(2, 2).onclick;
  let finish; h.queue.push(() => new Promise(resolve => { finish = resolve; }));
  const pending = h.elements.submit.click();
  h.elements.undo.onclick(); h.elements.reset.onclick(); staleCardHandler();
  assert.deepEqual(h.ids(), changed);
  finish({ok: true, json: async () => revealed()}); await pending;
  h.elements.undo.onclick(); h.elements.reset.onclick();
  staleCardHandler(); otherStaleCardHandler();
  assert.deepEqual(h.ids(), changed);
  assert.ok(!h.card(0, 1).className.includes('selected'));
});


test('live categories change with swaps and are restored by undo and reset', async () => {
  const h = harness(); await h.deal();
  const titles = () => [0, 1, 2].map(i => h.elements.rows.children[i * 2].textContent);
  const initial = titles();
  assert.match(initial[0], /Front.*trips/);
  assert.match(initial[1], /Middle.*quads/);
  assert.match(initial[2], /Back.*quads/);
  h.swap([0, 2], [2, 4]);
  assert.match(titles()[0], /Front.*pair/);
  h.elements.undo.click(); assert.deepEqual(titles(), initial);
  h.swap([0, 2], [2, 4]); h.elements.reset.click(); assert.deepEqual(titles(), initial);
  h.elements.undo.click(); assert.match(titles()[0], /Front.*pair/);
  assert.equal(h.calls.length, 1, 'Categories use only visible cards, without extra requests');
  assert.equal(h.elements.results.hidden, true, 'Dealer cards remain unrevealed');
});

test('new deals replace category rules; missing rules do not guess a category', async () => {
  const h = harness(); const game = dealt(); await h.deal(game);
  const firstTitle = () => h.elements.rows.children[0].textContent;
  assert.match(firstTitle(), /trips/);
  const secondDeal = dealt();
  secondDeal.rules.duplicate_faces = 'forbid_within_row';
  await h.deal(secondDeal);
  assert.match(firstTitle(), /forbidden/);
  delete game.rules; await h.deal(game);
  assert.match(firstTitle(), /category unavailable/);
});


test('checking displays precise issues without revealing the dealer or changing cards', async () => {
  const h = harness(); await h.deal(); const original = h.ids();
  h.reply({valid: false, issues: ['Middle (pair) is weaker than Front (trips).']});
  await h.elements.check.click();
  assert.equal(h.calls[1].url, '/api/validate');
  assert.deepEqual(h.calls[1].body.rows, dealt().rows.map(row => row.map(card => card.id)));
  assert.equal(h.calls[1].body.token, 'round-0');
  assert.equal(h.elements.validation.hidden, false);
  assert.equal(h.elements.validation.children[1].children[0].textContent, 'Middle (pair) is weaker than Front (trips).');
  assert.deepEqual(h.ids(), original);
  assert.equal(h.elements.results.hidden, true);
  assert.equal(h.elements.submit.hidden, false);
});

test('arrangement edits clear stale guidance, while checking does not consume undo history', async () => {
  const h = harness(); await h.deal(); h.swap();
  h.reply({valid: true, issues: []}); await h.elements.check.click();
  assert.match(h.elements.validation.children[0].textContent, /legal/);
  h.elements.undo.click(); assert.equal(h.elements.validation.hidden, true);
  h.reply({valid: false, issues: ['Fix Back.']}); await h.elements.check.click();
  h.swap(); assert.equal(h.elements.validation.hidden, true);
  h.reply({valid: false, issues: ['Fix Middle.']}); await h.elements.check.click();
  h.elements.reset.click(); assert.equal(h.elements.validation.hidden, true);
});

test('check locks editing while pending and failures allow another check', async () => {
  const h = harness(); await h.deal(); h.swap(); const original = h.ids();
  let finish; h.queue.push(() => new Promise(resolve => { finish = resolve; }));
  const pending = h.elements.check.click();
  assert.equal(h.elements.check.disabled, true);
  assert.equal(h.elements.submit.disabled, true);
  assert.equal(h.elements.undo.disabled, true);
  h.elements.check.onclick(); h.swap(); assert.deepEqual(h.ids(), original);
  assert.equal(h.calls.length, 2);
  finish({ok: false, json: async () => ({error: 'Round expired. Deal a new round.'})});
  await pending;
  assert.match(h.elements.status.textContent, /Round expired/);
  assert.equal(h.elements.check.disabled, false);
  assert.equal(h.elements.validation.hidden, true);
  h.reply({valid: true, issues: []}); await h.elements.check.click();
  assert.equal(h.elements.validation.hidden, false);
});

test('new deals and reveal clear validation; stale check handlers cannot reveal more data', async () => {
  const h = harness(); assert.equal(h.elements.check.disabled, true);
  await h.deal(); h.reply({valid: true, issues: []}); await h.elements.check.click();
  await h.deal(dealt(13)); assert.equal(h.elements.validation.hidden, true);
  h.reply({valid: true, issues: []}); await h.elements.check.click();
  h.reply(revealed()); await h.elements.submit.click();
  assert.equal(h.elements.validation.hidden, true);
  assert.equal(h.elements.check.disabled, true);
  const count = h.calls.length; await h.elements.check.onclick(); assert.equal(h.calls.length, count);
});

test('issue text is rendered as text rather than HTML', async () => {
  const h = harness(); await h.deal(); const issue = '<img src=x onerror=alert(1)>';
  h.reply({valid: false, issues: [issue]}); await h.elements.check.click();
  const item = h.elements.validation.children[1].children[0];
  assert.equal(item.textContent, issue);
  assert.equal(item.innerHTML, '');
});

function highlightedRows(h) {
  return [0, 1, 2].filter(index => {
    const title = h.elements.rows.children[index * 2];
    assert.equal(title.className.includes('order-conflict'), title.textContent.includes('Row order conflict'));
    return title.className.includes('order-conflict');
  });
}

test('check labels only involved rows and clears the labels after editing', async () => {
  const h = harness();
  await h.deal();
  h.reply({valid: false, issues: ['Back is weaker than Middle.'], order_rows: [1, 2]});
  await h.elements.check.click();
  assert.deepEqual(highlightedRows(h), [1, 2]);
  h.card(0, 0).click();
  assert.deepEqual(highlightedRows(h), [1, 2], 'Selecting a card alone leaves the layout and feedback intact');
  h.card(1, 0).click();
  assert.deepEqual(highlightedRows(h), []);
});

test('failed reveal highlights both rows and a corrected check removes the warning', async () => {
  const h = harness();
  await h.deal();
  h.reply({error: 'Middle is weaker than Front.', issues: ['Middle is weaker than Front.'], order_rows: [0, 1]}, false);
  await h.elements.submit.click();
  assert.deepEqual(highlightedRows(h), [0, 1]);
  assert.equal(h.elements.results.hidden, true);
  h.reply({valid: true, issues: []});
  await h.elements.check.click();
  assert.deepEqual(highlightedRows(h), []);
});

test('reveal shows each row reason beside its outcome and keeps the dealer tie label', async () => {
  const h = harness();
  await h.deal();
  const result = revealed();
  result.score.ties[0][0] = true;
  result.row_explanations = [
    'Both hands have equal strength. The dealer wins ties.',
    'You win on kicker (ace vs. king).',
    '<strong>The dealer wins on trip rank.</strong>',
  ];

  h.reply({valid: true, issues: []});
  await h.elements.check.click();
  assert.equal(h.elements.results.hidden, true);
  assert.equal(h.elements.results.children.length, 0);

  h.reply(result);
  await h.elements.submit.click();
  const panel = h.elements.results.children[0];
  const table = panel.children.find(element => element.tagName === 'TABLE');
  const rows = table.children.find(element => element.tagName === 'TBODY').children;
  assert.deepEqual(rows.map(row => row.children[0].textContent), ['Front', 'Middle', 'Back']);
  assert.deepEqual(rows.map(row => row.children[3].textContent), ['Tie · dealer wins', 'You win', 'Dealer wins']);
  assert.deepEqual(rows.map(row => row.children[3].children[0].textContent), result.row_explanations);
  assert.equal(rows[2].children[3].children[0].innerHTML, '');
});

function roundDownloadLink(h) {
  return h.elements.results.children[0]?.children.find(element => element.tagName === 'A');
}

function downloadedRound(link) {
  assert.ok(link, 'A completed reveal exposes the export link');
  assert.equal(link.download, 'triple-down-round.json');
  assert.ok(link.href.startsWith('data:application/json;charset=utf-8,'));
  return JSON.parse(decodeURIComponent(link.href.slice(link.href.indexOf(',') + 1)));
}

test('round export waits for a successful reveal and is removed when a new deal starts', async () => {
  const h = harness();
  assert.equal(roundDownloadLink(h), undefined);
  await h.deal();
  h.reply({valid: true, issues: []});
  await h.elements.check.click();
  assert.equal(roundDownloadLink(h), undefined);

  h.reply({error: 'Middle is weaker than Front.', issues: ['Fix the arrangement'], order_rows: [0, 1]}, false);
  await h.elements.submit.click();
  assert.equal(roundDownloadLink(h), undefined);
  assert.equal(h.elements.results.hidden, true);

  h.reply(revealed());
  await h.elements.submit.click();
  assert.ok(roundDownloadLink(h));
  await h.deal(dealt(13));
  assert.equal(h.elements.results.hidden, true);
  assert.equal(roundDownloadLink(h), undefined);
});

test('completed round JSON preserves public cards, rules and outcomes and excludes round tokens', async () => {
  const h = harness();
  const game = dealt();
  game.token = 'test-only-arrangement-token';
  game.rules.internal_note = 'test-only-rule-metadata';
  await h.deal(game);
  const result = revealed();
  result.players[0].rows = dealt(13).rows;
  result.players[1].rows[0][0].internal_note = 'test-only-card-metadata';
  result.token = 'test-only-reveal-token';
  result.score.player_wins = 1;
  result.score.ties[0][0] = true;
  result.row_explanations = ['Equal strengths — dealer wins.', 'A higher pair won.', 'The dealer had stronger trips.'];
  h.reply(result);
  await h.elements.submit.click();

  const exportLink = roundDownloadLink(h);
  const report = downloadedRound(exportLink);
  assert.deepEqual(Object.keys(report).sort(), ['rows', 'rules', 'score', 'version']);
  assert.equal(report.version, 1);
  assert.deepEqual(report.rules, {five_of_a_kind: 'highest', duplicate_faces: 'allow', equal_rows_legal: true});
  assert.deepEqual(report.score, {dealer_rows_won: 2, player_rows_won: 1});
  assert.deepEqual(report.rows.map(({name, winner, tie, explanation}) => [name, winner, tie, explanation]), [
    ['Front', 'dealer', true, 'Equal strengths — dealer wins.'],
    ['Middle', 'player', false, 'A higher pair won.'],
    ['Back', 'dealer', false, 'The dealer had stronger trips.'],
  ]);
  assert.deepEqual(report.rows.map(row => [row.dealer.cards.length, row.player.cards.length]), [[3, 3], [5, 5], [5, 5]]);
  assert.deepEqual(report.rows.map(row => [row.dealer.category, row.player.category]), [
    ['high card', 'high card'], ['pair', 'pair'], ['trips', 'trips'],
  ]);
  assert.deepEqual(report.rows[0].player.cards.slice(0, 2), [{id: 0, label: '2c-A'}, {id: 52, label: '2c-B'}]);
  assert.deepEqual(report.rows[0].dealer.cards[0], {id: 13, label: '5d-A'});
  assert.doesNotMatch(JSON.stringify(report), /test-only-/);
  assert.deepEqual(h.calls.map(call => call.url), ['/api/new', '/api/submit']);
});

test('round exports from older reveal responses use null for missing explanations', async () => {
  const h = harness();
  await h.deal();
  h.reply(revealed());
  await h.elements.submit.click();
  assert.deepEqual(downloadedRound(roundDownloadLink(h)).rows.map(row => row.explanation), [null, null, null]);
});

test('instructions and Dealer Lab open without requests or changing a selected card', async () => {
  const h = harness();
  await h.deal();
  h.card(0, 0).click();
  for (const id of ['guide', 'lab']) {
    h.elements[id + 'Button'].click();
    assert.equal(h.elements[id].open, true);
    assert.equal(h.card(0, 0).attributes['aria-pressed'], 'true');
  }
  assert.equal(h.calls.length, 1);
});

test('the current dealer stays visible while choosing the next level and swapping cards retains focus', async () => {
  const h = harness();
  await h.deal();
  h.elements.difficulty.value = 'Hard';
  assert.equal(h.elements.activeDealer.textContent, 'Medium dealer');
  assert.equal(h.elements.levelLabel.textContent, 'Next dealer');
  h.card(0, 0).click();
  assert.ok(h.card(0, 0).focused);
  h.card(1, 1).click();
  assert.ok(h.card(1, 1).focused);
  await h.deal({...dealt(), difficulty: 'Hard'});
  assert.equal(h.elements.activeDealer.textContent, 'Hard dealer');
});

test('a recovered round identifies the balanced fallback until the next deal', async () => {
  const h = harness();
  await h.deal({...dealt(), difficulty: 'Expert', fallback: true});
  assert.equal(h.elements.activeDealer.textContent, 'Balanced fallback');
  assert.match(h.elements.status.textContent, /Balanced fallback/);
  await h.deal({...dealt(), difficulty: 'Expert'});
  assert.equal(h.elements.activeDealer.textContent, 'Expert dealer');
});

test('session counts revealed rounds once, with dealer ties and player wins by row', async () => {
  const h = harness();
  const e = h.elements;
  assert.ok(e.session.hidden);
  await h.deal();
  h.reply({error: 'Invalid arrangement'}, false);
  await e.submit.click();
  assert.ok(e.session.hidden);
  const loss = revealed();
  loss.score.ties[0][0] = true;
  h.reply(loss);
  await e.submit.click();
  assert.equal(e.session.hidden, false);
  assert.equal(e.roundWins.textContent, '0 / 1');
  assert.equal(e.rowAverage.textContent, '1.00 / 3');
  await e.submit.onclick();
  assert.equal(h.calls.length, 3);
  await h.deal(dealt(13));
  assert.equal(e.roundWins.textContent, '0 / 1');
  const win = revealed();
  win.score.comparisons = [[false, false, true]];
  win.score.dealer_wins = 1;
  h.reply(win);
  await e.submit.click();
  assert.equal(e.roundWins.textContent, '1 / 2');
  assert.equal(e.rowAverage.textContent, '1.50 / 3');
  assert.deepEqual([e.frontWins, e.middleWins, e.backWins].map(el => el.textContent),
    ['1 / 2', '2 / 2', '0 / 2']);
});

test('clearing session totals requires confirmation and leaves the current arrangement intact', async () => {
  const h = harness();
  const e = h.elements;
  await h.deal();
  h.reply(revealed());
  await e.submit.click();
  await h.deal(dealt(13));
  h.swap();
  const layout = h.ids();
  h.confirm(false);
  e.clearSession.click();
  assert.equal(e.session.hidden, false);
  h.confirm(true);
  e.clearSession.click();
  assert.ok(e.session.hidden);
  assert.deepEqual(h.ids(), layout);
  assert.equal(e.undo.disabled, false);
  assert.equal(h.calls.length, 3);
  h.reply(revealed());
  await e.submit.click();
  assert.equal(e.roundWins.textContent, '0 / 1');
  assert.equal(e.middleWins.textContent, '1 / 1');
});

function dealerScores(h) {
  return h.elements.dealerScores.children.map(row => row.children.map(cell => cell.textContent));
}

test('dealer comparison groups reveals by dealt level and separates balanced fallback', async () => {
  const h = harness();
  const win = revealed();
  win.score.comparisons = [[false, false, true]];
  win.score.dealer_wins = 1;
  await h.deal({...dealt(), difficulty: 'Expert'});
  h.elements.difficulty.value = 'Easy';
  h.reply(win);
  await h.elements.submit.click();
  await h.deal({...dealt(13), difficulty: 'Expert', fallback: true});
  h.reply(revealed());
  await h.elements.submit.click();
  await h.deal({...dealt(26), difficulty: 'Expert'});
  h.reply(revealed());
  await h.elements.submit.click();
  await h.deal({...dealt(39), difficulty: 'Medium'});
  h.reply(win);
  await h.elements.submit.click();
  assert.deepEqual(dealerScores(h), [
    ['Expert', '1 / 2', '1.50 / 3'],
    ['Balanced fallback', '0 / 1', '1.00 / 3'],
    ['Medium', '1 / 1', '2.00 / 3'],
  ]);
  assert.equal(h.elements.roundWins.textContent, '2 / 4');
  assert.equal(h.elements.rowAverage.textContent, '1.50 / 3');
  assert.equal(h.calls.length, 8);
});

test('dealer comparison excludes failed and abandoned hands and clears with session stats', async () => {
  const h = harness();
  await h.deal();
  h.reply(revealed());
  await h.elements.submit.click();
  await h.deal({...dealt(13), difficulty: 'Hard'});
  h.reply({error: 'Invalid arrangement'}, false);
  await h.elements.submit.click();
  await h.deal({...dealt(26), difficulty: 'Easy'});
  h.confirm(false);
  h.elements.clearSession.click();
  assert.deepEqual(dealerScores(h), [['Medium', '0 / 1', '1.00 / 3']]);
  h.confirm(true);
  h.elements.clearSession.click();
  assert.deepEqual(dealerScores(h), []);
  h.reply(revealed());
  await h.elements.submit.click();
  assert.deepEqual(dealerScores(h), [['Easy', '0 / 1', '1.00 / 3']]);
});
