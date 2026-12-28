// A pretend host with made-up data, for tests and design work only.
// index.html never loads this. Try dev.html?platform=phone&s=hostile#agents
// Keep the shapes, ids and names exactly like the real server's: callers are the names
// things connect with (claude-code), targets are the agents ccu starts (claude).
(() => {
  const q = new URLSearchParams(location.search), s = q.get('s') || 'default', platform = q.get('platform') === 'phone' ? 'phone' : 'desktop';
  const now = Date.now() / 1000, copy = (v) => JSON.parse(JSON.stringify(v));
  const b64 = (o) => btoa(String.fromCharCode(...new TextEncoder().encode(JSON.stringify(o))));
  const request = (id, kind, actor, target, { ops, ...more } = {}, ttl = 522) => ({ id, kind, actor, target, expires: now + ttl, raw: b64({ v: 1, id, kind, actor, target, project: '', message: '', limits: {}, ...more }), ...(ops && { changes: ops, ...(ops.length === 1 && { op: ops[0].op }) }) });

  const tiers = {
    read: ['desktop_screenshot', 'window_list', 'screen_ocr', 'ui_tree', 'browser_tabs', 'browser_snapshot', 'browser_console', 'excel_read_range'],
    control: ['mouse_click', 'mouse_move', 'key_press', 'type_text', 'window_activate', 'browser_click', 'browser_navigate', 'browser_type'],
    dangerous: ['app_launch', 'clipboard_get', 'clipboard_set', 'browser_eval', 'browser_cdp', 'excel_write_range', 'window_close'],
  };
  const own = ['Read and edit files in its own copy of a project', "Run the project's test commands", 'Ask you before any other command, the internet or changes outside its copy'];
  const hook = (id, installed, last_ran = null) => ({ id, events: id === 'check' ? ['PreToolUse'] : ['SessionStart', 'UserPromptSubmit', 'Stop'], installed, outdated: false, pending: false, last_ran });
  const address = 'https://my-pc.example.ts.net/mcp';
  let state = {
    me: platform === 'phone' ? 'dev_pixel' : 'desktop', computer: { id: 'pc_7fK2', version: '0.2.0' }, locked: false, revision: 'ab12',
    requests: [request('req_start', 'agent_start', 'grok', 'codex-2', { project: 'website', message: 'Update the download page for version 2.4. Change the version number and file sizes, add the three new features to the list, and keep the old links working. The release notes are in docs/releases/2.4.md.', limits: { minutes: 30 } })],
    clients: {
      'claude-code': { enabled: true, expires_at: null, loopback_only: true, tiers: { read: 'allow', control: 'ask', dangerous: 'ask' }, tools: { clipboard_get: 'deny' } },
      codex: { enabled: true, expires_at: null, loopback_only: true, tiers: { read: 'ask', control: 'deny', dangerous: 'deny' }, tools: {} },
    },
    tools: Object.fromEntries(Object.entries(tiers).flatMap(([t, l]) => l.map((x) => [x, t]))),
    phones: [{ id: 'dev_pixel', name: 'Pixel 9', added: now - 20 * 86400, mark: '1a2b3c4d' }],
    hub: {
      enabled: true, reduced_protection: false, any_folder: false, isolated: true, running: true, problem: null,
      agents: {
        claude: { kind: 'claude', label: 'Claude Code', enabled: true, can: own }, 'codex-1': { kind: 'codex', label: 'Codex (work)', enabled: true, can: own },
        'codex-2': { kind: 'codex', label: 'Codex (personal)', enabled: true, can: own }, forge: { kind: 'forge', label: 'Forge', enabled: true, can: ["Work in the project's real folder, not a copy", "Do what Forge's own settings allow without asking", 'Ask you on your phone whenever Forge would ask'] },
      },
      projects: { 'music-app': { path: 'C:\\code\\music-app', tests: ['npm test'], enabled: true }, website: { path: 'C:\\code\\website', tests: ['npm run build', 'npm test'], enabled: true }, 'photo-import': { path: 'C:\\code\\photo-import', tests: [], enabled: false } },
      pairs: { 'grok>claude': 'ask', 'grok>codex-2': 'ask', 'claude-code>codex-1': 'allow', 'claude-code>codex-2': 'ask', 'claude-code>forge': 'ask', 'codex>claude': 'ask' },
      talk: { 'claude>codex-1': 'allow', 'codex-1>claude': 'ask', '@grok>@claude-code': 'ask', '@claude-code>@codex': 'allow' },
      windows: { 'claude-code': { read: 'allow', change: 'allow', run: 'ask' }, codex: { read: 'allow', change: 'allow', run: 'allow' }, cursor: { read: 'allow', change: 'allow', run: 'allow' } },
      limits: { runs: 2, minutes: 30, messages: 20 },
    },
    windows: [{ id: 'win_a', app: 'claude-code', folder: 'music-app', busy: true, seen: now - 20, waiting: 1 }, { id: 'win_b', app: 'codex', folder: 'website', busy: false, seen: now - 500, waiting: 0 }],
    hooks: [
      { app: 'claude-code', label: 'Claude Code', found: true, file: 'C:\\Users\\you\\.claude\\settings.json', problem: null, ours: [hook('check', true, now - 120), hook('messages', true, now - 1140)], others: [{ name: 'format.js', events: ['PostToolUse'] }, { name: 'notes.py', events: ['SessionStart'] }] },
      { app: 'codex', label: 'Codex', found: true, file: 'C:\\Users\\you\\.codex\\hooks.json', problem: null, ours: [hook('check', true, now - 80000), hook('messages', false)], others: [{ name: 'chime.sh', events: ['Stop'] }] },
      { app: 'cursor', label: 'Cursor', found: false, file: 'C:\\Users\\you\\.cursor\\hooks.json', problem: null, ours: [hook('check', false), hook('messages', false)], others: [] },
    ],
    runs: [
      { id: 'run_live', caller: 'grok', target: 'claude', project: 'music-app', status: 'working', started: now - 1140, ends: now + 655, last: 'Reading the tests for queue.ts', changes: 0, messages: 2 },
      { id: 'run_done', caller: 'claude-code', target: 'codex-1', project: 'website', status: 'done', started: now - 9000, ends: now - 7900, last: 'All 41 tests pass', changes: 3, messages: 1 },
      { id: 'run_no', caller: 'grok', target: 'claude', project: 'music-app', status: 'denied', started: null, ends: null, last: '', why: 'not approved (denied)', changes: 0, messages: 0 },
      { id: 'run_fail', caller: 'grok', target: 'claude', project: 'music-app', status: 'failed', started: now - 90000, ends: now - 88200, last: '', why: 'It ran out of time', changes: 0, messages: 0 },
    ],
    connect: [{ name: 'codex', label: 'Codex', found: true, connected: true, pending: false }, { name: 'cursor', label: 'Cursor', found: false, connected: false, pending: false }, { name: 'forge', label: 'Forge', found: true, connected: false, pending: false }],
    remote: { on: true, until: now + 9230, url: address, pairing_until: null, connected: true, blocked: null, problem: null }, screen: { on: false, level: null, until: null, blocked: null, problem: null },
  };
  let output = [
    ['text', "I'll start with the crash. Reading the tests for queue.ts first."], ['tool', 'Read src/player/queue.ts'], ['tool', 'Read test/queue.test.ts'],
    ['text', 'The queue assumes there is always a current track. With an empty playlist `tracks[index]` is undefined, and line 48 reads its title.'],
    ['tool', 'Edit src/player/queue.ts\n-  return this.tracks[this.index].title\n+  return this.tracks[this.index]?.title ?? null'], ['tool', 'Run npm test'],
    ['text', '40 of 41 tests pass. The last one checks the old behaviour, so I am updating it.'],
  ].map(([kind, text], i) => ({ n: i + 1, kind, text }));
  let audit = [
    [600, '@claude-code', 'agent_message', 'sent', '', { to: '@codex win_b', length: 41 }], [1140, 'grok', 'agent_start', 'approved', 'claude'], [1380, 'internet', 'grok_sign_in', 'approved', 'Grok'], [1560, 'ccu', 'remote', 'on', ''], [3000, 'claude-code', 'app_launch', 'rejected', 'denied', { name: 'notepad' }],
    [3000, 'claude-code', 'tool', 'denied', 'app_launch'], [7900, 'claude-code', 'agent_run', 'done', 'nothing more to do', null, 'codex-1'], [9000, 'claude-code', 'agent_start', 'allowed', 'pair is set to allow', null, 'codex-1'],
    [9400, 'desktop', 'change', 'done', 'pair_set', { op: 'pair_set', caller: 'codex', target: 'forge', mode: 'off' }], [86400, 'claude-code', 'browser_snapshot', 'allowed', 'tier rule read=allow'],
    [90000, 'desktop', 'remote_on', 'expired', 'grok'], [90500, 'grok', 'agent_start', 'denied', 'claude'], [200000, 'desktop', 'stop', 'done', ''],
  ].map(([ago, client, tool, outcome, reason, args, target]) => ({ ts: new Date((now - ago) * 1000).toISOString(), client, tool, outcome, reason, args: args || {}, ...(target && { target }) }));
  const item = (id, name, type, found, more = {}) => ({ id, name, type, found, version: null, signed_in: null, detail: '', actions: [], busy: false, last_result: null, ...more });
  const setup = { items: [
    item('claude', 'Claude Code', 'cli', true, { version: '2.1.40', signed_in: true, detail: 'C:\\Users\\you\\.local\\bin\\claude.exe' }),
    item('codex', 'Codex', 'cli', true, { version: '0.98.0', detail: 'C:\\Users\\you\\codex\\codex.exe' }),
    item('codex:codex-1', 'Codex (work)', 'cli', true, { signed_in: false, detail: 'Its own account and settings', actions: [{ id: 'signin_codex:codex-1', label: 'Sign in', command: 'codex.exe login' }] }),
    item('codex:codex-2', 'Codex (personal)', 'cli', true, { signed_in: true, detail: 'Its own account and settings' }),
    item('claude_app', 'Claude app', 'app', true, { version: '1.4.2' }), item('codex_app', 'Codex app', 'app', false),
    item('forge_app', 'Forge', 'app', true, { signed_in: false, detail: 'Not connected. In Forge, open Settings, Phone access, copy the link, then run: ccu pair-forge <link>' }), item('grok_app', 'Grok', 'app', false),
    item('tailscale', 'Tailscale', 'app', true, { version: '1.92.1', signed_in: true, detail: 'Connected' }),
    item('git', 'Git', 'cli', false, { actions: [{ id: 'install_git', label: 'Install', command: 'winget.exe install --id Git.Git --exact --source winget' }] }),
    item('extension', 'Chrome extension', 'app', false, { detail: 'Not connected. Open Chrome, or run: ccu pair' }),
  ] };
  const changes = "diff --git a/src/rack.py b/src/rack.py\n--- a/src/rack.py\n+++ b/src/rack.py\n@@ -1,3 +1,3 @@\n def power(rack):\n-    return rack.on\n+    return bool(rack.on)\n";

  const closed = { on: false, until: null, url: null, pairing_until: null, connected: false, blocked: null, problem: null };
  const nothing = { requests: [], runs: [], phones: [], windows: [], connect: state.connect.map((c) => ({ ...c, connected: false, found: c.name === 'codex' })), remote: closed };
  const bare = { agents: {}, projects: {}, pairs: {}, talk: {} };
  if (s === 'first') { Object.assign(state, nothing, { clients: { 'claude-code': state.clients['claude-code'] }, hub: { ...state.hub, ...bare, enabled: false, isolated: false } }); state.hooks.forEach((x) => { x.ours.forEach((o) => { o.installed = false; o.last_ran = null; }); x.others = []; }); }
  if (s === 'empty') Object.assign(state, nothing, { clients: {}, hub: { ...state.hub, ...bare } });
  if (s === 'empty' || s === 'first') audit = [];
  if (['quiet', 'closed', 'blocked', 'problem', 'huboff', 'connect'].includes(s)) state.requests = [];
  if (['closed', 'blocked', 'problem', 'huboff'].includes(s)) state.remote = { ...closed };
  if (s === 'old') state = { me: state.me, computer: state.computer, locked: false, requests: [], clients: {}, tools: {}, phones: [] };
  if (s === 'before') { delete state.hub.talk; delete state.hub.windows; delete state.hub.limits.messages; delete state.windows; delete state.hooks; } // a core without messages and hooks
  if (s === 'huboff') state.hub.enabled = false;
  if (s === 'locked') Object.assign(state, { locked: true, requests: [], remote: closed, runs: state.runs.map((r) => ({ ...r, status: r.status === 'working' ? 'stopped' : r.status })) });
  if (s === 'signin') { state.requests = [request('req_sign', 'grok_sign_in', 'internet', 'Grok', { message: 'Someone on the internet wants to connect as Grok. Type the code from the page Grok opened. If you did not start this just now, deny it.' }, 231)]; state.remote.connected = false; }
  if (s === 'blocked') { state.remote.blocked = "Choose first how agents run: as you, or as a separate user of this computer. It's in ccu's Settings, under Protection"; state.screen.blocked = 'Let Grok bot in first'; state.hub.isolated = false; }
  if (s === 'connect') Object.assign(state.remote, { connected: false, pairing_until: now + 500 });
  if (s === 'flood') state.remote.problem = "Many wrong requests are coming from the internet. Nothing got in. Shut Grok bot out if you don't need it now";
  if (s === 'problem') state.remote.problem = 'Closed for safety: An old Grok sign-in token was used again';
  if (s === 'on') { state.screen = { on: true, level: 'control', until: now + 400, blocked: null }; state.hub.isolated = false; state.hub.reduced_protection = true; }
  if (s === 'cursor') {
    Object.assign(state.connect[1], { found: true, connected: true }); Object.assign(state.hooks[2], { found: true, ours: [hook('check', true, now - 60), hook('messages', true, now - 300)], others: [{ name: 'guard.js', events: ['beforeMCPExecution'] }] });
    state.clients.cursor = { ...copy(state.clients.codex), tiers: { read: 'deny', control: 'deny', dangerous: 'deny' } }; Object.assign(state.hub.windows.cursor, { change: 'ask', run: 'ask' });
    Object.assign(state.hub.talk, { '@claude-code>@cursor': 'ask', '@cursor>@claude-code': 'ask' }); state.windows.push({ id: 'win_c', app: 'cursor', folder: 'website', busy: false, seen: now - 30, waiting: 1 });
  }
  if (s === 'hookbad') state.hooks[1].ours[0].outdated = true;
  if (s === 'hookodd') { Object.assign(state.hooks[0], { problem: "ccu can't read this file: not valid JSON (line 12)", ours: [hook('check', false), hook('messages', false)], others: [] }); state.hooks[1].ours = [hook('check', true), hook('messages', true)]; }
  if (s === 'hookoff') state.hooks[0].problem = 'This file switches all hooks off (disableAllHooks), so none of these run';
  if (s === 'hookwait') { state.hooks[1].ours[1].pending = true; state.requests = [request('req_hook', 'hook_on', 'desktop', 'codex/messages', { message: 'Add 3 lines to C:\\Users\\you\\.codex\\hooks.json' }, 566)]; }
  if (s === 'kinds') {
    state.requests = [state.requests[0], request('req_tool', 'tool', 'claude-code', 'app_launch', { message: 'app_launch {"name": "Calculator"}' }, 51),
      request('req_change', 'change', 'desktop', 'pair_set', { message: 'Let Codex start and message Forge [forge], after you approve each message', limits: { changes: 1 }, ops: [{ op: 'pair_set', caller: 'codex', target: 'forge', mode: 'ask' }] }, 566),
      request('req_talk', 'agent_message', '@claude-code', '@codex', { project: 'music-app', message: 'Did you already change the build script? The website build fails for me.', limits: { from: 'win_a', to: 'win_b' } }, 300),
      request('req_own', 'window_tool', 'claude-code', 'Bash', { project: 'music-app', message: 'git push origin main' }, 45), request('req_hook', 'hook_off', 'desktop', 'claude-code/check', { message: 'Take 1 line out of C:\\Users\\you\\.claude\\settings.json' }, 500),
      request('req_phone', 'pair_phone', 'desktop', 'Galaxy S24', { message: 'Add another phone, Galaxy S24 (check code 9c41e07b). It will be able to approve everything, like this one.' }, 268), request('req_sign', 'grok_sign_in', 'internet', 'Grok', { message: 'Someone on the internet wants to connect as Grok.' }, 231)];
  }
  if (s === 'long') {
    const long = 'Codex for the accounting department';
    state.hub.agents['codex-1'].label = long; state.phones[0].name = 'Pixel 9 Pro Fold of the living room'; state.hub.projects['a-very-long-project-name-x'] = { path: `C:\\code\\${'deeply\\nested\\'.repeat(8)}project`, tests: ['npm run test:everything -- --coverage --reporter=dot'], enabled: true };
    state.clients['accounting-assistant-from-work-01'] = { ...copy(state.clients.codex), loopback_only: false, expires_at: new Date((now + 30 * 86400) * 1000).toISOString() };
    for (let i = 3; i < 7; i++) state.hub.agents[`codex-${i}`] = { kind: 'codex', label: `Codex number ${i}`, enabled: true, can: own };
    state.hub.pairs['accounting-assistant-from-work-01>codex-1'] = 'ask';
    state.requests.push(request('req_long', 'agent_start', 'accounting-assistant-from-work-01', 'codex-1', { project: 'a-very-long-project-name-x', message: 'Add up the numbers.\n'.repeat(30) }));
  }
  if (s === 'hostile') {
    const evil = '<img src=x onerror="window.pwned=1"><script>window.pwned=1</script>\u202Eexe.gnp\u202C\u200B \u2066' + 'W'.repeat(300);
    state.hub.agents.claude.label = evil; state.hub.agents.claude.can = [evil, evil]; state.hub.pairs[`${evil}>claude`] = 'ask'; state.runs[1].why = evil; state.connect[0].label = evil; state.hub.projects[`p${evil}`] = { path: evil, tests: [evil], enabled: true };
    state.clients[evil] = copy(state.clients.codex); state.windows[0].folder = evil; state.hub.problem = evil;
    Object.assign(state.hooks[0], { file: evil, problem: evil, label: evil, others: [{ name: evil, events: [evil] }] }); state.hooks[1].ours[0].events = [evil];
    Object.assign(state.runs[0], { project: evil, last: evil }); state.runs[2].project = evil; state.phones[0].name = evil; state.remote = { ...closed, blocked: evil, problem: evil }; state.tools[evil] = 'odd'; state.computer.version = evil;
    state.requests = [request('req_evil', 'agent_start', evil, evil, { project: evil, message: evil }), request('req_e2', evil, 'grok', evil), request('req_e3', 'agent_message', `@${evil}`, evil, { message: evil }), request('req_e4', 'window_tool', evil, evil, { message: evil }), request('req_e5', 'hook_on', 'desktop', evil)];
    output = [{ n: 1, kind: 'text', text: evil }, { n: 2, kind: evil, text: `javascript:alert(1) ${evil}` }];
    audit = [{ ts: evil, client: evil, tool: evil, outcome: evil, reason: evil, args: { [evil]: evil } }, { ts: new Date(now * 1000).toISOString(), client: evil, tool: 'agent_start', outcome: 'approved', reason: evil, args: {} }];
    Object.assign(setup.items[2], { name: evil, detail: `${evil} run: ccu ${evil}`, last_result: evil, actions: [{ id: 'x', label: evil, command: evil }] });
  }

  /** What the server works out from the rest, in its order. */
  const steps = () => {
    const h = state.hub, on = h ? Object.keys(h.agents).filter((n) => h.agents[n].enabled && h.agents[n].kind !== 'forge') : [], todo = [...new Set(on.map((n) => (h.agents[n].kind === 'claude' ? 'claude' : n)))].filter((n) => !dev.signedIn.includes(n));
    const may = Object.entries(h?.pairs || {}).some(([k, m]) => m !== 'off' && h.agents[k.split('>')[1]]?.enabled), talks = Object.values(h?.talk || {}).some((m) => m !== 'off');
    const agent = Boolean(h?.enabled) && ((may && (h.any_folder || Object.values(h.projects).some((x) => x.enabled))) || talks), own = Boolean(h?.reduced_protection && !h.renew), ran = Boolean(h?.isolated || own || (talks && !on.length));
    const left = h?.isolated ? todo : own ? todo.filter((n) => n !== 'claude') : []; // Claude Code has the owner's sign-in then
    return [{ id: 'phone', done: state.phones.length > 0 }, { id: 'agent', done: agent }, { id: 'account', done: ran }, { id: 'signin', done: !left.length, agents: left }];
  };
  const listeners = [], outcomes = {}, apply = {};
  const emit = (e) => listeners.forEach((fn) => fn(e)), changed = () => setTimeout(() => emit({ type: 'changed' }), 10);
  const rank = { deny: 0, off: 0, ask: 1, allow: 2 };
  function plan(op) { // -> [does it loosen, how to do it]
    const h = state.hub, c = state.clients[op.name];
    switch (op.op) {
      case 'unlock': return [true, () => { state.locked = false; }];
      case 'lock': return [false, () => { state.locked = true; }];
      case 'hub': return [op.enabled, () => { h.enabled = op.enabled; }];
      case 'agent_set': {
        if (!h.agents[op.name] && !op.kind) return null;
        const { op: _op, name, ...fields } = op;
        return [Boolean(op.enabled), () => { h.agents[name] = { enabled: false, can: own, ...h.agents[name], ...fields }; }];
      }
      case 'agent_remove': return h.agents[op.name] ? [false, () => { delete h.agents[op.name]; for (const k in h.pairs) if (k.split('>')[1] === op.name) delete h.pairs[k]; }] : null;
      case 'pair_set': { const k = `${op.caller}>${op.target}`; return [rank[op.mode] > rank[h.pairs[k] || 'off'], () => { if (op.mode === 'off') delete h.pairs[k]; else h.pairs[k] = op.mode; }]; }
      case 'talk_set': { const k = `${op.sender}>${op.receiver}`; return [rank[op.mode] > rank[h.talk[k] || 'off'], () => { h.talk[k] = op.mode; }]; }
      case 'window_rules': { const { op: _op, app, ...rules } = op, w = h.windows[app]; return [Object.entries(rules).some(([k, v]) => rank[v] > rank[w[k]]), () => { Object.assign(w, rules); }]; }
      case 'limits': { const { op: _op, ...max } = op; return [Object.entries(max).some(([k, v]) => v > h.limits[k]), () => { Object.assign(h.limits, max); }]; }
      case 'reduced_protection': return [op.on, () => { h.reduced_protection = op.on; }];
      case 'any_folder': return [op.on, () => { h.any_folder = op.on; }];
      case 'project_set': return [op.enabled !== false, () => { h.projects[op.name] = { ...h.projects[op.name], ...(op.path && { path: op.path }), ...(op.tests && { tests: op.tests }), ...('enabled' in op && { enabled: op.enabled }) }; }];
      case 'project_remove': return [Boolean(h.any_folder) && h.projects[op.name]?.enabled === false, () => { delete h.projects[op.name]; }];
      case 'client_remove': return [false, () => { delete state.clients[op.name]; for (const k in h.pairs) if (k.split('>')[0] === op.name) delete h.pairs[k]; }];
      case 'client_add': return [true, () => { state.clients[op.name] = { ...copy(state.clients['claude-code']), loopback_only: false }; }];
      case 'client_rules': {
        const loosens = op.enabled || Object.entries(op.tiers || {}).some(([t, r]) => rank[r] > rank[c.tiers[t]]) || Object.values(op.tools || {}).some((r) => rank[r] > 0);
        return [loosens, () => { Object.assign(c.tiers, op.tiers); Object.assign(c.tools, op.tools); for (const k in c.tools) if (c.tools[k] === 'default') delete c.tools[k]; if ('enabled' in op) c.enabled = op.enabled; }];
      }
      default: return null;
    }
  }
  const names = { claude: 'Claude Code', 'claude-code': 'Claude Code', codex: 'Codex', cursor: 'Cursor', forge: 'Forge', grok: 'Grok bot' }, app = (n) => names[n] || n;
  const labelled = (n) => { const label = state.hub.agents[n]?.label || n; return label === n ? n : `${label} [${n}]`; }, party = (n) => (n === '@grok' ? 'Grok bot' : n[0] === '@' ? `your ${app(n.slice(1))} windows` : labelled(n));
  const mode = (m, each = 'time') => (m === 'allow' ? ' WITHOUT asking you' : `, after you approve each ${each}`), first = (o) => Object.entries(o || {})[0] || [];
  const does = { read: 'look at your screen, windows and pages', control: 'click and type', dangerous: 'run programs, use the clipboard and write files' }, does2 = { read: 'read files', change: 'change files', run: 'run commands and do everything else' };
  /** The server's sentences, for the changes that the tests ask for. */
  const sentence = (o) => ({
    unlock: () => 'Unlock ccu, so agents can work again', hub: () => 'Turn on messages between agents, following your rules under Permissions',
    pair_set: () => `Let ${app(o.caller)} start and message ${labelled(o.target)}${mode(o.mode, 'message')}`, talk_set: () => `Let ${party(o.sender)} message ${party(o.receiver)}${mode(o.mode, 'message')}`,
    client_add: () => `Let ${app(o.name)} connect to ccu, from this computer only. Its key never runs out. It may use no tool of this computer until you allow it`,
    client_rules: () => { const [t, m] = first(o.tiers), [x, d] = first(o.tools); return t ? `Let ${app(o.name)} ${does[t]}${mode(m)}` : x ? `Let ${app(o.name)} use the tool ${x}${mode(d)}` : `Let ${app(o.name)} use ccu again`; },
    window_rules: () => { const { op: _op, app: a, ...rules } = o, [what, m] = first(rules); return `Let your ${app(a)} windows ${does2[what]}${mode(m)}`; },
    limits: () => (o.runs ? `Let ${o.runs} agents work at the same time` : o.minutes ? `Let each agent work for ${o.minutes} minutes` : `Let each agent send ${o.messages} messages, and let each of your windows take ${o.messages} before you type in it again`),
    agent_set: () => `Turn on the agent ${o.label ? `${o.label} [${o.name}]` : labelled(o.name)}`, project_set: () => `Let agents work in ${o.name}: ${o.path || state.hub.projects[o.name]?.path}`, project_remove: () => `Let agents work on copies of ${state.hub.projects[o.name]?.path} again`, reduced_protection: () => "Reduced protection: agents run as you, and so does the part of ccu that Grok bot talks to. They could read and change your files and ccu's own settings", any_folder: () => 'Let agents on this computer pick the folder when they start another agent: it works on a copy of any of your Git projects',
  }[o.op]());
  let serial = 0;
  const asked = (ops, how) => ask('change', ops.length === 1 ? ops[0].op : `${ops.length} changes`, how, { changes: ops, ...(ops.length === 1 && { op: ops[0].op }), message: ops.map(sentence).join('\n'), limits: { changes: ops.length } });
  /** A change that waits ends when what it would change isn't as it was any more. */
  function end(done) {
    const what = ['op', 'caller', 'target', 'sender', 'receiver', 'app', 'name'], clash = (a, b) => what.every((k) => a[k] === b[k]) && Object.keys(a).some((k) => !what.includes(k) && k in b);
    for (const r of state.requests.filter((x) => x.changes)) if (r.changes.some((o) => !plan(o) || done.some((d) => clash(o, d)))) finish(r.id, 'voided');
  }
  function ask(kind, target, how, more = {}) {
    const id = `req_ui${++serial}`;
    const { message = 'Asked from this app', limits = {}, ...rest } = more;
    apply[id] = how; state.requests.push({ ...request(id, kind, state.me, target, { message, limits }), expires: Date.now() / 1000 + 600, ...rest }); changed();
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
    opened: [], copied: [], dims: [], saves: true, signIns: 0, paired: 0, calls: [], down: s === 'down' ? 'not_running' : null, install: q.get('install'), slowInstall: false, installError: null, installed: null,
    signedIn: s === 'first' || s === 'empty' ? [] : ['claude', 'codex-1', 'codex-2', 'codex-3', 'codex-4', 'codex-5', 'codex-6'], folder: { path: 'C:\\code\\website', name: 'website', problem: null }, isolateError: null, slowIsolate: false, isolated: null, tailscale: true,
    /** Works before the page has asked, too. */
    finishInstall() { dev.slowInstall = false; dev.installed?.(); },
    get state() { return state; }, get audit() { return audit; },
    /** What an agent writes, and maybe that it is over, in one go. */
    write(text, status) { output.push({ n: output.length + 1, kind: 'text', text }); if (status) { state.runs[0].status = status; changed(); } },
    settle(outcome) { finish(state.requests.at(-1).id, outcome); },
    change(fn) { fn(state); changed(); },
    event: (e) => emit(e),
    drop(reason) { dev.down = reason; emit({ type: 'connection', connected: false, reason }); },
    back() { dev.down = null; emit({ type: 'connection', connected: true, reason: null }); },
  };

  async function installs(method) {
    if (method === 'GET') return { status: 200, body: { need: dev.install, installed: dev.install === 'install' ? null : '0.2.0', offer: '0.2.7' } };
    if (dev.slowInstall) await new Promise((r) => { dev.installed = r; });
    if (dev.installError) return { status: 500, body: { error: dev.installError } };
    dev.install = null; dev.down = null;
    return { status: 200, body: { status: 'done' } };
  }

  async function isolates({ agent }) {
    if (dev.slowIsolate) await new Promise((r) => { dev.isolated = r; });
    if (dev.isolateError) return { status: 500, body: { error: dev.isolateError } };
    if (agent) dev.signedIn.push(agent); else Object.assign(state.hub, { isolated: true, renew: false });
    return done();
  }

  function answer(method, path, body = {}) {
    if (path === '/host/install' && platform === 'desktop') return installs(method);
    if (path === '/host/folder' && platform === 'desktop') return { status: 200, body: dev.folder || {} };
    if (path === '/host/isolate' && platform === 'desktop') return isolates(body);
    if (path === '/host/start') { dev.down = null; return { status: 200, body: { status: 'done' } }; }
    if (path === '/host/login-item') return platform === 'phone' ? { status: 404, body: { error: 'not here' } } : { status: 200, body: { on: Boolean(body?.on) } };
    if (path === '/host/private' && platform === 'desktop') return { status: 200, body: { on: body.on } };
    if (path === '/host/copy' && platform === 'desktop') { dev.copied.push(body.text); return { status: 200, body: { status: 'done' } }; }
    if (dev.down) return { status: 0, body: { error: "can't reach ccu", reason: dev.down } };
    if (s === 'error') return { status: 500, body: { error: 'The policy file is damaged' } };
    if (path === '/host/patch/read') return { status: 200, body: { text: changes, cut: false } };
    if (path === '/host/patch/save') return { status: 200, body: dev.saves ? { status: 'saved', file: `C:\\Users\\you\\Downloads\\${body.project}-${body.run}.patch` } : { status: 'cancelled' } };
    const url = new URL(path, 'http://x'), p = url.pathname, id = p.split('/')[3];
    if (method === 'GET') {
      if (/^\/v1\/hooks\//.test(p)) { const [, , , app, name] = p.split('/'), h = state.hooks.find((x) => x.app === app); return h.problem ? { status: 400, body: { error: h.problem } } : { status: 200, body: { file: h.file, entry: h.ours.find((o) => o.id === name).events.map((e) => `"${e}": [{ "hooks": [{ "type": "command", "command": "ccu hook ${name}" }] }]`).join('\n') } }; }
      if (p === '/v1/state') return { status: 200, body: { ...copy(state), ...(!['old', 'before'].includes(s) && { steps: steps() }), now: Date.now() / 1000 } };
      if (p === '/v1/audit') return { status: 200, body: { entries: copy(audit) } };
      if (p === '/v1/setup') return { status: 200, body: { ...copy(setup), open: Boolean(dev.claudeOpen) } };
      if (/^\/v1\/requests\//.test(p)) return outcomes[id] ? { status: 200, body: { status: outcomes[id] } } : state.requests.some((r) => r.id === id) ? { status: 200, body: { status: 'awaiting_approval' } } : { status: 404, body: { error: 'unknown request' } };
      if (/\/output$/.test(p)) { const after = Number(url.searchParams.get('after') || 0); return { status: 200, body: { items: output.filter((i) => i.n > after), next: String(output.at(-1).n), done: !['starting', 'working', 'waiting'].includes(state.runs.find((r) => r.id === id)?.status) } }; }
    }
    if (p === '/v1/change') {
      const plans = (body.changes || [body]).map(plan);
      if (!plans.every(Boolean)) return { status: 400, body: { error: 'an agent is one of claude, codex, forge' } };
      const how = () => plans.forEach(([, fn]) => fn());
      if (plans.some(([loosens]) => loosens)) return asked(body.changes || [body], how);
      how(); end(body.changes || [body]); return done();
    }
    if (p === '/v1/team') {
      const ops = [{ op: 'hub', enabled: true }, ...body.kinds.flatMap((kind) => { const name = kind === 'codex' ? 'codex-1' : kind; return [{ op: 'agent_set', name, kind, label: names[kind], enabled: true }, { op: 'pair_set', caller: 'claude-code', target: name, mode: 'ask' }]; }), { op: 'any_folder', on: true }, ...(body.run_as === 'me' && !state.hub.reduced_protection ? [{ op: 'reduced_protection', on: true }] : [])];
      return asked(ops, () => ops.forEach((o) => plan(o)[1]()));
    }
    if (p === '/v1/connect') {
      const c = state.connect.find((x) => x.name === body.name);
      if (body.on === false) { c.connected = false; delete state.clients[c.name]; return done(); }
      const r = ask('change', 'client_add', () => { c.connected = true; state.clients[c.name] = { ...copy(state.clients['claude-code']), tiers: { read: 'deny', control: 'deny', dangerous: 'deny' } }; }, { op: 'client_add', changes: [{ op: 'client_add', name: c.name }], message: sentence({ op: 'client_add', name: c.name }), limits: { changes: 1 } });
      if (c.name === 'forge') Object.assign(r.body, { url: 'http://127.0.0.1:8830/mcp', token: 'example-key-not-real' });
      return r;
    }
    if (p === '/v1/hooks') {
      const o = state.hooks.find((x) => x.app === body.app).ours.find((x) => x.id === body.hook), set = () => { Object.assign(o, { installed: body.on, outdated: false, pending: false, last_ran: null }); };
      const guards = body.hook === 'check' && Object.values(state.hub.windows[body.app]).some((m) => m !== 'allow');
      if (body.on || guards) return ask(body.on ? 'hook_on' : 'hook_off', `${body.app}/${body.hook}`, set);
      set(); return done();
    }
    if (p === '/v1/stop') { state.locked = true; state.requests = []; state.remote.on = state.screen.on = false; state.runs.forEach((r) => { if (['awaiting_approval', 'starting', 'working', 'waiting'].includes(r.status)) r.status = 'stopped'; }); return done(); }
    if (p === '/v1/remote/pairing') { state.remote.pairing_until = Date.now() / 1000 + 600; return done(); }
    if (p === '/v1/remote/disconnect') { state.remote.connected = false; return done(); }
    if (p === '/v1/remote' || p === '/v1/screen') {
      const key = p.slice(4), set = () => { state[key] = { ...state[key], on: body.on, level: body.level, until: body.on ? Date.now() / 1000 + body.minutes * 60 : null, url: body.on && key === 'remote' ? address : null }; };
      if (body.on) return ask(`${key}_on`, 'grok', set, { limits: { minutes: body.minutes, level: body.level } });
      set(); return done();
    }
    if (/\/deny$/.test(p)) return finish(id, 'denied') ? { status: 200, body: { status: 'denied' } } : { status: 400, body: { error: 'unknown or already used request' } };
    if (/^\/v1\/runs\/.*\/stop$/.test(p)) { state.runs.find((r) => r.id === id).status = 'stopped'; return done(); }
    if (/^\/v1\/devices\//.test(p)) {
      if (state.phones.length === 1) return { status: 400, body: { error: 'This is your only phone. Pair another first, or run `ccu reset-phones` as administrator' } };
      const phone = state.phones.find((x) => x.id === id);
      return ask('remove_phone', phone.name, () => { state.phones = state.phones.filter((x) => x !== phone); }, { message: `Remove the phone ${phone.name} (check code ${phone.mark}, added 2026-01-02 03:04).` });
    }
    if (p === '/v1/pair/start') return { status: 200, body: { code: 'K7PM-X2QD', expires: Date.now() / 1000 + 299, computer: 'pc_7fK2', host: dev.tailscale ? '100.101.102.103' : null, port: 8834, fingerprint: '0123456789abcdef'.repeat(4) } };
    if (p === '/v1/setup/setup_claude') { if (dev.claudeOpen) return { status: 400, body: { error: 'Claude Code is open already. Look for its window' } }; dev.claudeOpen = true; return { status: 200, body: { status: 'started' } }; }
    if (/^\/v1\/setup\/signin_codex/.test(p)) { dev.signedIn.push(decodeURIComponent(id).slice(13)); dev.change(() => {}); return { status: 200, body: { status: 'started' } }; }
    if (/^\/v1\/setup\//.test(p)) { const i = setup.items.find((x) => x.actions.some((a) => a.id === decodeURIComponent(id))); i.busy = true; setTimeout(() => { Object.assign(i, { busy: false, found: true, last_result: 'Finished' }); }, 4000); return { status: 200, body: { status: 'started' } }; }
    return { status: 404, body: { error: 'not found' } };
  }

  // text=1.6 does what a phone's large text setting does: every size in the page grows, and nothing else does.
  const scale = Number(q.get('text')) || 1;
  if (scale !== 1) {
    addEventListener('load', () => {
      const grow = (rules) => { for (const r of rules) { const size = r.style?.fontSize; if (size && !/inherit|em$|%$/.test(size)) r.style.fontSize = `calc((${size}) * ${scale})`; else if (!size && r.style?.font) r.style.font = r.style.font.replace(/clamp\([^)]*\)|[\d.]+px/, (n) => `calc(${n} * ${scale})`); if (r.cssRules?.length) grow(r.cssRules); } };
      for (const sheet of document.styleSheets) grow(sheet.cssRules);
    });
  }

  window.ccu = {
    platform, room: Number(q.get('room')) || 0,
    async call(method, path, body) {
      dev.calls.push({ method, path, body });
      if (s === 'loading') return new Promise(() => {});
      await new Promise((r) => setTimeout(r, 5));
      return copy(await answer(method, path, body));
    },
    onEvent(fn) { listeners.push(fn); },
    ...(platform === 'phone' && { openApproval(id) { dev.opened.push(id); }, openSignIn() { dev.signIns++; }, copy(text) { dev.copied.push(text); }, pair() { dev.paired++; }, dim(on) { dev.dims.push(on); } }),
  };
})();
