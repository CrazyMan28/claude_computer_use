import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../js/store.js';

function fake() {
  const f = {
    state: { requests: [], hub: { enabled: false } }, outcomes: {}, calls: [], next: null, listener: null,
    platform: 'desktop',
    onEvent(fn) { f.listener = fn; },
    async call(method, path, body) {
      f.calls.push([method, path, body]);
      if (f.down) return { status: 0, body: { error: 'no answer', reason: 'not_running' } };
      if (path === '/v1/state') return { status: 200, body: structuredClone(f.state) };
      if (method === 'GET' && path.startsWith('/v1/requests/')) {
        const s = f.outcomes[path.slice(13)];
        return s ? { status: 200, body: { status: s } } : { status: 404, body: { error: 'unknown request' } };
      }
      const n = f.next; f.next = null;
      return n || { status: 200, body: { status: 'done' } };
    },
  };
  return f;
}

async function asked() {
  const f = fake(); const s = createStore(f);
  await s.refresh();
  f.next = { status: 200, body: { status: 'awaiting_approval', id: 'r1' } };
  f.state.requests = [{ id: 'r1', kind: 'change' }];
  await s.change('hub', { op: 'hub', enabled: true });
  return { f, s };
}

test('awaiting approval is remembered as pending, and the state stays off', async () => {
  const { s } = await asked();
  assert.equal(s.pending.get('hub').id, 'r1');
  assert.equal(s.state.hub.enabled, false);
});

test('approval settles from the next state', async () => {
  const { f, s } = await asked();
  f.outcomes.r1 = 'approved'; f.state = { requests: [], hub: { enabled: true } };
  await s.refresh();
  assert.equal(s.pending.has('hub'), false);
  assert.equal(s.state.hub.enabled, true);
  assert.equal(s.notes.has('hub'), false);
});

for (const [outcome, words] of [['denied', /denied/i], ['expired', /time/i], ['voided', /ask again/i], [undefined, /no longer waiting/i]]) {
  test(`a request that ends as ${outcome} leaves a note`, async () => {
    const { f, s } = await asked();
    if (outcome) f.outcomes.r1 = outcome;
    f.state.requests = [];
    await s.refresh();
    assert.equal(s.pending.has('hub'), false);
    assert.match(s.notes.get('hub').text, words);
  });
}

test('a dead link while settling keeps it pending', async () => {
  const { f, s } = await asked();
  const real = f.call; f.state.requests = [];
  f.call = async (m, p, b) => (p.startsWith('/v1/requests/') ? { status: 0, body: {} } : real(m, p, b));
  await s.refresh();
  assert.equal(s.pending.has('hub'), true);
});

test('a refusal shows the server words next to the control', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  f.next = { status: 400, body: { error: 'Pair your phone first' } };
  await s.change('hub', { op: 'hub', enabled: true });
  assert.equal(s.notes.get('hub').text, 'Pair your phone first');
  assert.equal(s.busy.size, 0);
});

test('a second press while busy sends nothing', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  await Promise.all([s.change('hub', { op: 'hub', enabled: true }), s.change('hub', { op: 'hub', enabled: true })]);
  assert.equal(f.calls.filter((c) => c[1] === '/v1/change').length, 1);
});

test('the last press counts: it is sent once the first is answered', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  const [a, b, c] = await Promise.all(['ask', 'allow', 'off'].map((mode) => s.change('pair:x>y', { op: 'pair_set', mode })));
  assert.deepEqual(f.calls.filter((x) => x[1] === '/v1/change').map((x) => x[2].mode), ['ask', 'off']);
  assert.deepEqual([a.ok, b, c.ok], [true, null, true]);
  assert.equal(s.busy.size, 0);
});

test('a looser press that nobody wants any more does not stay waiting', async () => {
  const quick = async (platform) => {
    const f = fake(); f.platform = platform; const opened = []; f.openApproval = (id) => opened.push(id);
    const s = createStore(f); await s.refresh();
    f.next = { status: 200, body: { status: 'awaiting_approval', id: 'r1' } };
    await Promise.all([s.change('pair:x>y', { mode: 'allow' }), s.change('pair:x>y', { mode: 'off' })]);
    assert.equal(s.pending.size, 0);
    assert.deepEqual(opened, []);
    return f.calls.filter((x) => x[0] === 'POST').map((x) => [x[1], x[2]?.mode]);
  };
  assert.deepEqual(await quick('desktop'), [['/v1/change', 'allow'], ['/v1/requests/r1/deny', undefined], ['/v1/change', 'off']]);
  // The phone's page may not deny. The server ends the first by itself, now or when the second is approved.
  assert.deepEqual(await quick('phone'), [['/v1/change', 'allow'], ['/v1/change', 'off']]);
});

test('turning down goes out while a looser change still waits', async () => {
  const { f, s } = await asked();
  await s.change('hub', { op: 'hub', enabled: false });
  assert.deepEqual(f.calls.filter((c) => c[1] === '/v1/change').map((c) => c[2].enabled), [true, false]);
  // The server ends the looser one by itself then. That is what the owner wanted, so nothing is said about it.
  f.outcomes.r1 = 'voided'; f.state.requests = [];
  await s.refresh();
  assert.deepEqual([s.pending.size, s.notes.size], [0, 0]);
});

test('a note goes when its setting changes, and not when another one does', async () => {
  const { f, s } = await asked();
  f.outcomes.r1 = 'denied'; f.state.requests = [];
  await s.refresh();
  f.state.revision = 'new'; f.state.hub.limits = { runs: 9 };
  await s.refresh();
  assert.match(s.notes.get('hub').text, /denied/i);
  f.state.hub.enabled = true;
  await s.refresh();
  assert.equal(s.notes.has('hub'), false);
});

test('a note that asks for a phone goes when there is one', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  f.next = { status: 400, body: { error: 'Pair your phone first' } };
  await s.change('hub', { op: 'hub', enabled: true });
  f.state.phones = [{ id: 'dev_a' }]; await s.refresh();
  assert.equal(s.notes.has('hub'), false);
});

test('notes that were read go with the page, and one nobody saw yet stays', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  s.notes.set('hub', { tone: 'bad', text: 'a', seen: true }); s.notes.set('lock', { tone: 'bad', text: 'b' });
  s.leave();
  assert.deepEqual([...s.notes.keys()], ['lock']);
});

test('an answer of the app itself says nothing about ccu', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  f.down = true; await s.refresh();
  f.call = async () => ({ status: 200, body: {} });
  await s.call('POST', '/host/copy', { text: 'x' });
  assert.equal(s.conn.connected, false);
});

test('lost connection keeps the last state and says why', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  f.down = true; await s.refresh();
  assert.equal(s.conn.connected, false);
  assert.equal(s.conn.reason, 'not_running');
  assert.ok(s.state);
  f.down = false; await s.refresh();
  assert.equal(s.conn.connected, true);
});

test('a throwing host counts as offline, not a crash', async () => {
  const f = fake(); const s = createStore(f);
  f.call = async () => { throw new Error('boom'); };
  await s.refresh();
  assert.equal(s.conn.connected, false);
  assert.equal(s.loading, false);
});

test('a server error is shown as an error, not as offline', async () => {
  const f = fake(); const s = createStore(f);
  f.call = async () => ({ status: 500, body: { error: 'broken file' } });
  await s.refresh();
  assert.equal(s.error, 'broken file');
  assert.equal(s.conn.connected, true);
});

test('changed events during a refresh cause exactly one more', async () => {
  const f = fake(); const s = createStore(f);
  s.listen();
  const a = s.refresh(); f.listener({ type: 'changed' }); f.listener({ type: 'changed' });
  await a;
  assert.equal(f.calls.filter((c) => c[1] === '/v1/state').length, 2);
});

test('stop reports parts that failed and never claims success offline', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  f.next = { status: 200, body: { status: 'done', failed: 1 } };
  assert.match((await s.stopAll()).text, /1 part did not stop/i);
  f.down = true;
  const r = await s.stopAll();
  assert.equal(r.ok, false);
  assert.match(r.text, /not stopped/i);
});

test('run output is read by cursor and never doubled', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  const pages = { '': { items: [{ n: 1, text: 'a' }], next: 'c1', done: false }, c1: { items: [{ n: 1, text: 'a' }, { n: 2, text: 'b' }], next: 'c2', done: true } };
  f.call = async (m, p) => ({ status: 200, body: pages[new URL('http://x' + p).searchParams.get('after') || ''] || { items: [], next: 'c2', done: true } });
  await s.readOutput('run_x'); await s.readOutput('run_x');
  assert.deepEqual(s.output.get('run_x').items.map((i) => i.n), [1, 2]);
  // The run may be over while more pages are left, so only an empty one is the last.
  assert.equal(s.output.get('run_x').done, false);
  await s.readOutput('run_x');
  assert.equal(s.output.get('run_x').done, true);
});

test('a list of changes goes out as one request', async () => {
  const f = fake(); const s = createStore(f); await s.refresh();
  await s.change('agent-new', [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'claude' }]);
  await s.change('one', [{ op: 'lock' }]);
  assert.deepEqual(f.calls.filter((c) => c[1] === '/v1/change').map((c) => c[2]), [{ changes: [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'claude' }] }, { op: 'lock' }]);
});

test('time follows the computer, not a phone clock that is off', async () => {
  const f = fake(); const s = createStore(f);
  f.state.now = Date.now() / 1000 - 300;
  await s.refresh();
  assert.ok(Math.abs(s.now() - (Date.now() / 1000 - 300)) < 2);
  delete f.state.now; await s.refresh();
  assert.ok(Math.abs(s.now() - Date.now() / 1000) < 2);
});

test('on the phone, a change made there opens its approval straight away', async () => {
  for (const [platform, opened] of [['phone', ['r1']], ['desktop', []]]) {
    const got = [], f = fake(); f.platform = platform; f.openApproval = (id) => got.push(id);
    const s = createStore(f); await s.refresh();
    f.next = { status: 200, body: { status: 'awaiting_approval', id: 'r1' } };
    f.state.requests = [{ id: 'r1', kind: 'change' }];
    await s.change('hub', { op: 'hub', enabled: true });
    assert.deepEqual(got, opened);
  }
});
