// Everything the screens know, and the only code that talks to the host.
// A change that needs the phone is kept as "pending" and settled from the
// server's answer. Nothing here ever assumes a change went through.

import { normalize } from './view.js';

const SETTLED = {
  denied: 'Denied. Nothing changed.',
  expired: 'It ran out of time. Nothing changed.',
  voided: 'Something else changed first, so this was cancelled. Ask again.',
};
const GONE = 'That request is no longer waiting. Ask again if you still want it.';
const MAX_ITEMS = 2000;

export function createStore(ccu) {
  const watchers = new Set();
  let running = null, again = false;

  let skew = 0;
  const s = {
    platform: ccu.platform === 'phone' ? 'phone' : 'desktop',
    state: null, loading: true, error: null, seen: null,
    conn: { connected: true, reason: null },
    pending: new Map(), notes: new Map(), busy: new Set(), output: new Map(),
    setup: null, audit: null,
    /** Seconds, by the computer's clock. A phone's own can be minutes off. */
    now: () => Date.now() / 1000 + skew,

    watch(fn) { watchers.add(fn); return () => watchers.delete(fn); },
    changed() { watchers.forEach((fn) => fn()); },

    async call(method, path, body) {
      try {
        const r = await ccu.call(method, path, body);
        const status = Number(r?.status) || 0;
        const data = r?.body && typeof r.body === 'object' ? r.body : {};
        if (status) s.conn = { connected: true, reason: null };
        else s.conn = { connected: false, reason: data.reason || data.error || null };
        return { ok: status >= 200 && status < 300, status, body: data };
      } catch {
        s.conn = { connected: false, reason: null };
        return { ok: false, status: 0, body: {} };
      }
    },

    /** Overlapping calls share one fetch, plus one more if something changed meanwhile. */
    refresh() {
      if (running) { again = true; return running; }
      running = (async () => {
        do { again = false; await fetchState(); } while (again);
      })().finally(() => { running = null; });
      return running;
    },

    listen() {
      ccu.onEvent((e) => {
        if (e?.type === 'changed') s.refresh();
        else if (e?.type === 'connection') {
          s.conn = { connected: Boolean(e.connected), reason: e.reason || null };
          if (e.connected) s.refresh(); else s.changed();
        }
      });
    },

    /** Ask the server for something on behalf of one control. */
    async ask(key, method, path, body) {
      if (s.busy.has(key) || s.pending.has(key)) return null;
      s.busy.add(key); s.notes.delete(key); s.changed();
      const r = await s.call(method, path, body);
      if (r.ok && r.body.status === 'awaiting_approval' && r.body.id) {
        s.pending.set(key, { id: r.body.id });
        if (s.platform === 'phone') ccu.openApproval?.(r.body.id); // whoever asked is holding the phone that approves
      } else if (!r.ok) s.notes.set(key, { tone: 'bad', text: r.body.error || (r.status ? `ccu refused (${r.status})` : "Can't reach ccu. Nothing changed.") });
      if (r.ok) await s.refresh();
      s.busy.delete(key);
      s.changed();
      return r;
    },
    /** One change, or a list of them that needs a single approval. */
    change: (key, op) => s.ask(key, 'POST', '/v1/change', !Array.isArray(op) ? op : op.length === 1 ? op[0] : { changes: op }),

    async stopAll() {
      const r = await s.call('POST', '/v1/stop');
      let out;
      if (!r.ok) out = { ok: false, text: `Not stopped: ${r.body.error || "can't reach ccu"}. Try again, or run "ccu lock" on the computer.` };
      else if (r.body.failed) out = { ok: false, text: `Locked, but ${r.body.failed} part${r.body.failed > 1 ? 's' : ''} did not stop. Check the computer.` };
      else out = { ok: true, text: 'Everything is stopped.' };
      await s.refresh();
      return out;
    },

    async readOutput(id) {
      const o = s.output.get(id) || { items: [], cursor: null, done: false, error: null, reading: false, cut: false };
      s.output.set(id, o);
      if (o.reading) return;
      o.reading = true;
      const after = o.cursor === null ? '' : `?after=${encodeURIComponent(o.cursor)}`;
      const r = await s.call('GET', `/v1/runs/${encodeURIComponent(id)}/output${after}`);
      o.reading = false;
      if (r.ok) {
        const last = o.items.at(-1)?.n ?? -Infinity;
        const fresh = (Array.isArray(r.body.items) ? r.body.items : []).filter((i) => i && !(i.n <= last));
        o.items.push(...fresh);
        if (o.items.length > MAX_ITEMS) { o.items = o.items.slice(-MAX_ITEMS); o.cut = true; }
        o.more = fresh.length > 0 && !r.body.done;
        if (r.body.next !== undefined && r.body.next !== null) o.cursor = r.body.next;
        o.done = Boolean(r.body.done); o.error = null;
      } else o.error = r.body.error || "Can't read the output right now.";
      s.changed();
    },

    async readAudit() {
      const r = await s.call('GET', '/v1/audit?limit=200');
      s.audit = r.ok ? { entries: Array.isArray(r.body.entries) ? r.body.entries : [] } : { ...s.audit, error: r.body.error || "Can't read the log right now." };
      s.changed();
    },

    async readSetup() {
      const r = await s.call('GET', '/v1/setup');
      s.setup = r.ok ? { ...r.body, items: Array.isArray(r.body.items) ? r.body.items : [] } : { ...s.setup, error: r.body.error || "Can't check your tools right now." };
      s.changed();
    },
  };

  async function fetchState() {
    const r = await s.call('GET', '/v1/state');
    s.loading = false;
    if (r.ok) {
      skew = typeof r.body.now === 'number' ? r.body.now - Date.now() / 1000 : 0;
      s.state = normalize(r.body); s.error = null; s.seen = s.now();
      await settle();
    } else if (r.status) s.error = r.body.error || `ccu answered with an error (${r.status}).`;
    s.changed();
  }

  async function settle() {
    const waiting = new Set(s.state.requests.map((q) => q.id));
    await Promise.all([...s.pending].filter(([, p]) => !waiting.has(p.id)).map(async ([key, p]) => {
      const r = await s.call('GET', `/v1/requests/${encodeURIComponent(p.id)}`);
      if (!r.status || r.body.status === 'awaiting_approval') return; // ask again next time
      s.pending.delete(key);
      if (r.body.status === 'approved') again = true; // the state above may be older than the approval
      else s.notes.set(key, { tone: 'bad', text: SETTLED[r.body.status] || GONE });
    }));
  }

  return s;
}
