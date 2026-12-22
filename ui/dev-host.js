// A pretend host with made-up data, for tests and design work only.
// index.html never loads this. Try dev.html?platform=phone&s=hostile#runs
(() => {
  const q = new URLSearchParams(location.search), s = q.get('s') || 'default', platform = q.get('platform') === 'phone' ? 'phone' : 'desktop';
  const now = Date.now() / 1000, copy = (v) => JSON.parse(JSON.stringify(v));
  const b64 = (o) => btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(o))));
  const request = (id, kind, actor, target, more = {}, ttl = 480) => ({ id, kind, actor, target, expires: now + ttl, raw: b64({ v: 1, id, kind, actor, target, ...more }) });

  const tiers = {
    read: ['desktop_screenshot', 'window_list', 'screen_ocr', 'ui_tree', 'browser_tabs', 'browser_snapshot', 'browser_console', 'excel_read_range'],
    control: ['mouse_click', 'mouse_move', 'key_press', 'type_text', 'window_activate', 'browser_click', 'browser_navigate', 'browser_type'],
    dangerous: ['app_launch', 'clipboard_get', 'clipboard_set', 'browser_eval', 'browser_cdp', 'excel_write_range', 'window_close'],
  };
  const codex = ['Read and edit files in its own copy of a project', "Run the project's test commands", 'Ask you before using the network'];
  let state = {
    me: platform === 'phone' ? 'dev_pixel' : 'desktop', computer: { id: 'pc_7fK2', version: '0.2.0' }, locked: false, revision: 'ab12',
    requests: [
      request('req_start', 'agent_start', 'grok', 'claude', { project: 'music-app', message: 'Fix the crash when a playlist is empty. The stack trace points at queue.ts, line 48. Add a test for it, then run the whole suite and tell me what failed.' }),
      request('req_tool', 'tool', 'grok', 'desktop_screenshot', { project: null, message: 'desktop_screenshot {"monitor": 1}' }, 52),
    ],
    clients: {
      grok: { enabled: true, expires_at: new Date((now + 30 * 86400) * 1000).toISOString(), loopback_only: false, tiers: { read: 'ask', control: 'ask', dangerous: 'deny' }, tools: { type_text: 'deny', window_list: 'allow' } },
      'claude-code': { enabled: true, expires_at: null, loopback_only: true, tiers: { read: 'allow', control: 'allow', dangerous: 'ask' }, tools: {} },
    },
    tools: Object.fromEntries(Object.entries(tiers).flatMap(([t, l]) => l.map((x) => [x, t]))),
    phones: [{ id: 'dev_pixel', name: 'Pixel 9', added: now - 9 * 86400 }],
    hub: {
      enabled: true, reduced_protection: false, isolated: true, running: true,
      agents: {
        claude: { kind: 'claude', label: 'Claude Code', enabled: true, can: ['Read and edit files in its own copy of a project', "Run the project's test commands", 'Ask you before running anything else'] },
        'codex-1': { kind: 'codex', label: 'Codex (work)', enabled: true, can: codex },
        'codex-2': { kind: 'codex', label: 'Codex (home)', enabled: false, can: codex },
        forge: { kind: 'forge', label: 'Forge', enabled: true, can: ['Start, text and stop a Forge chat', 'Read its replies'] },
      },
      projects: { 'music-app': { path: 'C:\\code\\music-app', tests: ['npm test', 'npm run lint'], enabled: true }, 'home-lab': { path: 'C:\\code\\home-lab', tests: [], enabled: false } },
      pairs: { 'grok>claude': 'ask', 'grok>codex-1': 'ask', 'claude>codex-1': 'allow', 'codex-1>claude': 'ask', 'claude>forge': 'ask' }, limits: { runs: 2, minutes: 30 },
    },
    runs: [
      { id: 'run_live', caller: 'grok', target: 'claude', project: 'music-app', status: 'working', started: now - 540, ends: now + 1260, last: 'Reading the tests for queue.ts' },
      { id: 'run_wait', caller: 'claude', target: 'codex-1', project: 'music-app', status: 'waiting', started: now - 200, ends: now + 1600, last: 'Wants to fetch a package' },
      { id: 'run_done', caller: 'claude', target: 'codex-1', project: 'home-lab', status: 'done', started: now - 9000, ends: now - 7900, last: 'All 41 tests pass' },
      { id: 'run_fail', caller: 'grok', target: 'claude', project: 'music-app', status: 'failed', started: now - 90000, ends: now - 88200, last: 'Ran out of time' },
    ],
    remote: { on: false, until: null, url: null, connected: false, blocked: null }, screen: { on: false, level: null, until: null, blocked: null },
  };
  let output = [
    ['text', "I'll start with the crash. Reading the tests for queue.ts first."], ['tool', 'Read src/player/queue.ts'], ['tool', 'Read test/queue.test.ts'],
    ['text', 'The queue assumes there is always a current track. With an empty playlist `tracks[index]` is undefined, and line 48 reads its title.'],
    ['tool', 'Edit src/player/queue.ts\n-  return this.tracks[this.index].title\n+  return this.tracks[this.index]?.title ?? null'], ['tool', 'Run npm test'],
    ['text', '40 of 41 tests pass. The last one checks the old behaviour, so I am updating it.'],
  ].map(([kind, text], i) => ({ n: i + 1, kind, text }));
  let audit = [
    [60, 'grok', 'agent_start', 'awaiting_approval', 'claude'], [95, 'grok', 'desktop_screenshot', 'approved', '', { monitor: 1 }], [310, 'grok', 'type_text', 'denied', 'type_text is off for grok', { text: '(12 characters)' }],
    [560, 'desktop', 'change', 'done', 'pair_set', { caller: 'claude', target: 'forge', mode: 'ask' }], [600, 'claude-code', 'browser_snapshot', 'allowed', ''], [4000, 'grok', 'remote_on', 'expired', 'remote'],
    [90000, 'claude-code', 'app_launch', 'approved', '', { name: 'notepad' }], [90500, 'desktop', 'stop', 'done', ''],
  ].map(([ago, client, tool, outcome, reason, args]) => ({ ts: new Date((now - ago) * 1000).toISOString(), client, tool, outcome, reason, args: args || {} }));
  const setup = { items: [
    { id: 'claude', name: 'Claude Code', type: 'cli', found: true, version: '2.1.40', signed_in: true, detail: '', actions: [] },
    { id: 'codex', name: 'Codex', type: 'cli', found: false, version: null, signed_in: null, detail: '', actions: [{ id: 'install-codex', label: 'Install Codex', command: 'npm install -g @openai/codex' }] },
    { id: 'forge', name: 'Forge', type: 'app', found: true, version: '1.8.0', signed_in: false, detail: 'Open Forge and turn on device pairing.', actions: [{ id: 'open-forge', label: 'Open Forge to sign in', command: 'Forge.exe --pair' }] },
    { id: 'tailscale', name: 'Tailscale', type: 'app', found: true, version: '1.92.1', signed_in: true, detail: '', actions: [] },
  ] };

  if (s === 'empty') Object.assign(state, { requests: [], runs: [], phones: [], clients: {} }, { hub: { ...state.hub, agents: {}, projects: {}, pairs: {} } });
  if (s === 'empty') audit = [];
  if (s === 'quiet') state.requests = [];
  if (s === 'old') state = { me: state.me, computer: state.computer, locked: false, requests: [], clients: {}, tools: {}, phones: [] };
  if (s === 'huboff') { state.hub.enabled = false; state.requests = []; }
  if (s === 'locked') Object.assign(state, { locked: true, requests: [], runs: state.runs.map((r) => ({ ...r, status: ['working', 'waiting'].includes(r.status) ? 'stopped' : r.status })) });
  if (s === 'signin') state.requests = [request('req_sign', 'grok_sign_in', 'grok', 'hub')];
  if (s === 'blocked') { state.remote.blocked = 'Needs the separate account. Run ccu isolate'; state.screen.blocked = 'Grok has not signed in yet'; state.hub.isolated = false; }
  if (s === 'connect') state.remote = { on: true, until: now + 3500, url: 'https://desk.tail1234.ts.net/mcp', connected: false, pairing_until: now + 500, blocked: null, problem: null };
  if (s === 'problem') state.remote.problem = 'Closed for safety: An old Grok sign-in token was used again';
  if (s === 'on') { state.remote = { on: true, until: now + 7000, url: 'https://desk.tail1234.ts.net/mcp', connected: true, blocked: null }; state.screen = { on: true, level: 'control', until: now + 400, blocked: null }; state.hub.isolated = false; state.hub.reduced_protection = true; }
  if (s === 'hostile') {
    const evil = '<img src=x onerror="window.pwned=1"><script>window.pwned=1</script>\u202Eexe.gnp\u202C\u200B \u2066' + 'W'.repeat(300);
    state.hub.agents.claude.label = evil; state.hub.agents.claude.can = [evil, evil]; state.hub.projects[`p${evil}`] = { path: evil, tests: [evil], enabled: true };
    Object.assign(state.runs[0], { project: evil, last: evil }); state.phones[0].name = evil; state.remote.blocked = evil; state.tools[evil] = 'odd'; state.computer.version = evil;
    state.requests = [request('req_evil', 'agent_start', evil, evil, { project: evil, message: evil }), request('req_e2', evil, 'grok', evil)];
    output = [{ n: 1, kind: 'text', text: evil }, { n: 2, kind: evil, text: `javascript:alert(1) ${evil}` }];
    audit = [{ ts: evil, client: evil, tool: evil, outcome: evil, reason: evil, args: { [evil]: evil } }];
    Object.assign(setup.items[1], { name: evil, detail: evil, last_result: evil, actions: [{ id: 'x', label: evil, command: evil }] });
  }

  const listeners = [], outcomes = {}, apply = {};
  const emit = (e) => listeners.forEach((fn) => fn(e)), changed = () => setTimeout(() => emit({ type: 'changed' }), 10);
  const rank = { deny: 0, off: 0, ask: 1, allow: 2 };
  function plan(op) { // -> [does it loosen, how to do it]
    const h = state.hub, c = state.clients[op.name];
    switch (op.op) {
      case 'unlock': return [true, () => { state.locked = false; }];
      case 'lock': return [false, () => { state.locked = true; }];
      case 'hub': return [op.enabled, () => { h.enabled = op.enabled; }];
      case 'agent_set': return [op.enabled, () => Object.assign(h.agents[op.name], { enabled: op.enabled })];
      case 'pair_set': { const k = `${op.caller}>${op.target}`; return [rank[op.mode] > rank[h.pairs[k] || 'off'], () => { h.pairs[k] = op.mode; }]; }
      case 'limits': return [op.runs > h.limits.runs || op.minutes > h.limits.minutes, () => { h.limits = { runs: op.runs, minutes: op.minutes }; }];
      case 'reduced_protection': return [op.on, () => { h.reduced_protection = op.on; }];
      case 'project_set': return [op.enabled !== false, () => { h.projects[op.name] = { ...h.projects[op.name], ...(op.path && { path: op.path }), ...(op.tests && { tests: op.tests }), ...('enabled' in op && { enabled: op.enabled }) }; }];
      case 'project_remove': return [false, () => { delete h.projects[op.name]; }];
      case 'client_remove': return [false, () => { delete state.clients[op.name]; }];
      case 'client_rules': {
        const loosens = op.enabled || Object.entries(op.tiers || {}).some(([t, r]) => rank[r] > rank[c.tiers[t]]) || Object.values(op.tools || {}).some((r) => rank[r] > 0);
        return [loosens, () => { Object.assign(c.tiers, op.tiers); Object.assign(c.tools, op.tools); for (const k in c.tools) if (c.tools[k] === 'default') delete c.tools[k]; if ('enabled' in op) c.enabled = op.enabled; }];
      }
      default: return null;
    }
  }
  let serial = 0;
  function ask(kind, target, how) {
    const id = `req_ui${++serial}`;
    apply[id] = how; state.requests.push(request(id, kind, state.me, target, { message: 'Asked from this app' }, 600)); changed();
    return { status: 200, body: { status: 'awaiting_approval', id } };
  }
  const done = () => { changed(); return { status: 200, body: { status: 'done' } }; };
  function finish(id, outcome) {
    if (!state.requests.some((r) => r.id === id)) return false;
    state.requests = state.requests.filter((r) => r.id !== id); outcomes[id] = outcome;
    if (outcome === 'approved') apply[id]?.();
    changed(); return true;
  }

  const dev = window.ccuDev = {
    opened: [], signIns: 0, paired: 0, calls: [], down: s === 'down' ? 'not_running' : null,
    get state() { return state; },
    settle(outcome) { finish(state.requests.at(-1).id, outcome); },
    change(fn) { fn(state); changed(); },
    drop(reason) { dev.down = reason; emit({ type: 'connection', connected: false, reason }); },
    back() { dev.down = null; emit({ type: 'connection', connected: true, reason: null }); },
  };

  function answer(method, path, body = {}) {
    if (path === '/host/start') { dev.down = null; return { status: 200, body: { status: 'done' } }; }
    if (path === '/host/login-item') return platform === 'phone' ? { status: 404, body: { error: 'not here' } } : { status: 200, body: { on: Boolean(body?.on) } };
    if (dev.down) return { status: 0, body: { error: "can't reach ccu", reason: dev.down } };
    if (s === 'error') return { status: 500, body: { error: 'The policy file is damaged' } };
    const url = new URL(path, 'http://x'), p = url.pathname, id = p.split('/')[3];
    if (method === 'GET') {
      if (p === '/v1/state') return { status: 200, body: copy(state) };
      if (p === '/v1/audit') return { status: 200, body: { entries: copy(audit) } };
      if (p === '/v1/setup') return { status: 200, body: copy(setup) };
      if (/^\/v1\/requests\//.test(p)) return outcomes[id] ? { status: 200, body: { status: outcomes[id] } } : state.requests.some((r) => r.id === id) ? { status: 200, body: { status: 'awaiting_approval' } } : { status: 404, body: { error: 'unknown request' } };
      if (/\/output$/.test(p)) { const after = Number(url.searchParams.get('after') || 0); return { status: 200, body: { items: output.filter((i) => i.n > after), next: String(output.at(-1).n), done: id !== 'run_live' } }; }
    }
    if (p === '/v1/change') { const [loosens, how] = plan(body) || []; if (!how) return { status: 400, body: { error: 'unknown operation' } }; if (loosens) return ask('change', body.op, how); how(); return done(); }
    if (p === '/v1/stop') { state.locked = true; state.requests = []; state.remote.on = state.screen.on = false; state.runs.forEach((r) => { if (['starting', 'working', 'waiting'].includes(r.status)) r.status = 'stopped'; }); return done(); }
    if (p === '/v1/remote/pairing') { state.remote.pairing_until = Date.now() / 1000 + 600; return done(); }
    if (p === '/v1/remote/disconnect') { state.remote.connected = false; return done(); }
    if (p === '/v1/remote' || p === '/v1/screen') {
      const key = p.slice(4), set = () => { state[key] = { ...state[key], on: body.on, level: body.level, until: body.on ? Date.now() / 1000 + body.minutes * 60 : null, url: body.on && key === 'remote' ? 'https://desk.tail1234.ts.net/mcp' : null }; };
      if (body.on) return ask(`${key}_on`, key, set);
      set(); return done();
    }
    if (/\/deny$/.test(p)) return finish(id, 'denied') ? { status: 200, body: { status: 'denied' } } : { status: 400, body: { error: 'unknown or already used request' } };
    if (/^\/v1\/runs\/.*\/stop$/.test(p)) { state.runs.find((r) => r.id === id).status = 'stopped'; return done(); }
    if (/^\/v1\/devices\//.test(p)) { state.phones = state.phones.filter((x) => x.id !== id); return done(); }
    if (p === '/v1/pair/start') return { status: 200, body: { code: 'K7PM-X2QD', expires: Date.now() / 1000 + 299, computer: 'pc_7fK2', host: '100.101.102.103', port: 8834, fingerprint: '0123456789abcdef'.repeat(4) } };
    if (/^\/v1\/setup\//.test(p)) { const i = setup.items.find((x) => x.actions.some((a) => a.id === id)); i.busy = true; setTimeout(() => { Object.assign(i, { busy: false, found: true, version: '0.98.0', signed_in: false, last_result: 'Installed' }); }, 4000); return { status: 200, body: { status: 'started' } }; }
    return { status: 404, body: { error: 'not found' } };
  }

  window.ccu = {
    platform,
    async call(method, path, body) {
      dev.calls.push({ method, path, body });
      if (s === 'loading') return new Promise(() => {});
      await new Promise((r) => setTimeout(r, 5));
      return copy(answer(method, path, body));
    },
    onEvent(fn) { listeners.push(fn); },
    ...(platform === 'phone' && { openApproval(id) { dev.opened.push(id); }, openSignIn() { dev.signIns++; }, pair() { dev.paired++; } }),
  };
})();
