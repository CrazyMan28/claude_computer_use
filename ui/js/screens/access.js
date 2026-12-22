import { h } from '../dom.js';
import { clock, minutes, tierMode, TIERS, timeLeft, toolMode, toolsByTier, toRule, visible, whoName } from '../view.js';
import { choice, confirm, copyable, lever, section, status, text, toggle, WORD } from '../parts.js';

const TIER = {
  read: ['Look', 'Sees the screen, windows and pages. Changes nothing.'],
  control: ['Click and type', 'Moves the mouse, types, switches windows and tabs.'],
  dangerous: ['Run and change', 'Runs programs, reads the clipboard, writes files.'],
};
const absent = (what) => h('p', { class: 'why' }, `This version of ccu has no ${what} yet.`);

export default function access(c) {
  return [h('h1', {}, 'Access'), hub(c), remote(c), screen(c), projects(c), limits(c), tools(c), reduced(c)];
}

function hub(c) {
  const v = c.st.hub;
  return section('hub', 'Agent hub', 'Lets agents start and text each other on this computer.', !v ? absent('agent hub') : [
    h('div', { class: 'line' }, h('span', {}, v.enabled && v.running === false ? "On, but it isn't running" : 'Let agents reach each other'),
      toggle(c, { key: 'hub', label: 'Agent hub', on: v.enabled, blocked: v.blocked, flip: (on) => c.s.change('hub', { op: 'hub', enabled: on }) })),
    status(c, 'hub'), v.blocked && h('p', { class: 'why' }, text(v.blocked))]);
}

function remote(c) {
  const v = c.st.remote, m = c.ui.minutes, wait = Boolean(c.pending('remote'));
  const send = (body) => c.s.ask('remote', 'POST', '/v1/remote', body);
  return section('remote', 'Remote access for Grok', 'Opens a public address so Grok can reach the hub from the internet. It closes by itself.', !v ? absent('remote access') : v.on ? [
    h('p', { class: 'on' }, `On until ${clock(v.until, c.now)}`, h('small', {}, timeLeft(v.until, c.now))),
    h('button', { class: 'danger', disabled: c.offline || c.s.busy.has('remote'), on: { click: () => send({ on: false }) } }, 'Turn off now'), status(c, 'remote'),
    connect(c, v)]
    : [v.blocked && h('p', { class: 'why' }, text(v.blocked)), v.problem && h('p', { class: 'why' }, text(v.problem)),
      choice({ label: 'How long', value: m, options: [30, 60, 240, 480].map((x) => [x, minutes(x)]), disabled: c.offline || wait || Boolean(v.blocked), pick: (x) => c.set({ minutes: x }) }),
      h('button', { class: 'main', disabled: c.offline || wait || Boolean(v.blocked) || c.s.busy.has('remote'), on: { click: () => send({ on: true, minutes: m }) } }, `Turn on for ${minutes(m)}`), status(c, 'remote')]);
}

/** Signing Grok in or out. The code itself is typed in a native screen on the phone. */
function connect(c, v) {
  const open = v.pairing_until > c.now;
  return h('div', { class: 'connect', key: 'connect' },
    h('h3', {}, v.connected ? 'Grok is signed in' : 'Grok is not signed in'),
    v.url && [h('p', {}, 'In Grok, add a connector with this address:'), copyable(c, v.url, 'address')],
    open ? [h('p', {}, c.phone ? 'Grok opens a page with a code. Type that code here.' : 'Grok opens a page with a code. To finish, type it in the ccu app on your phone.'),
      c.phone && h('button', { class: 'main', key: 'code', on: { click: () => c.ccu.openSignIn() } }, "Enter Grok's code")]
      : h('button', { key: 'pairing', disabled: c.offline || c.s.busy.has('pairing'), on: { click: () => c.s.ask('pairing', 'POST', '/v1/remote/pairing', {}) } }, 'Allow connecting for 10 minutes'),
    status(c, 'pairing'),
    v.connected && confirm(c, { key: 'signout', ask: 'Sign Grok out', yes: 'Sign Grok out for good', run: () => c.s.ask('signout', 'POST', '/v1/remote/disconnect', {}) }), status(c, 'signout'));
}

function screen(c) {
  const v = c.st.screen, { level, screenMinutes: m } = c.ui, off = c.offline || Boolean(c.pending('screen')) || Boolean(v?.blocked);
  const send = (body) => c.s.ask('screen', 'POST', '/v1/screen', body);
  return section('screen', 'Screen control for Grok', 'Lets Grok see this computer, and use the mouse and keyboard if you choose.', !v ? absent('screen control') : v.on ? [
    h('p', { class: 'on' }, `${v.level === 'control' ? 'Grok can look, click and type' : 'Grok can look'} until ${clock(v.until, c.now)}`, h('small', {}, timeLeft(v.until, c.now))),
    h('button', { class: 'danger', disabled: c.offline || c.s.busy.has('screen'), on: { click: () => send({ on: false }) } }, 'Turn off now'), status(c, 'screen')]
    : [v.blocked && h('p', { class: 'why' }, text(v.blocked)), v.problem && h('p', { class: 'why' }, text(v.problem)),
      choice({ label: 'What Grok may do', value: level, options: [['look', 'Look only', 'Sees the screen'], ['control', 'Look, click and type', 'Uses the mouse and keyboard']], disabled: off, pick: (x) => c.set({ level: x }) }),
      level === 'control' && h('p', { class: 'why' }, 'This is close to full control of your computer. ccu blocks terminals, password managers and its own windows, but that lowers the risk rather than removing it.'),
      choice({ label: 'How long', value: m, options: [5, 10, 15].map((x) => [x, minutes(x)]), disabled: off, pick: (x) => c.set({ screenMinutes: x }) }),
      h('button', { class: 'main', disabled: off || c.s.busy.has('screen'), on: { click: () => send({ on: true, level, minutes: m }) } }, `Let Grok ${level === 'control' ? 'click and type' : 'look'} for ${minutes(m)}`), status(c, 'screen')]);
}

function projects(c) {
  if (!c.st.hub) return null;
  const all = Object.entries(c.st.hub.projects);
  return section('projects', 'Projects', ['The only folders agents can be sent to work in.', "Each run works in its own copy of the last commit. Changes you haven't committed are not included."],
    !all.length && !c.ui.project && h('p', {}, 'No projects yet, so agents have nowhere to work.'),
    all.map(([name, p]) => {
      const key = `project:${name}`;
      if (c.ui.project?.old === name) return form(c);
      return h('div', { class: 'project', key: name },
        h('div', { class: 'line' }, h('b', {}, text(name)), toggle(c, { key, label: visible(name), on: p.enabled, flip: (on) => c.s.change(key, { op: 'project_set', name, enabled: on }) })),
        h('p', { class: 'code' }, text(p.path)),
        h('p', {}, p.tests?.length ? ['Tests it may run: ', p.tests.map((t, i) => [i > 0 && ', ', h('code', {}, text(t))])] : 'No test commands'),
        status(c, key),
        h('div', { class: 'row' }, h('button', { class: 'quiet', disabled: c.offline, id: `edit-${name}`, 'aria-label': `Edit ${visible(name)}`, on: { click: () => c.set({ project: { old: name, name, path: p.path || '', tests: (p.tests || []).join('\n') } }) } }, 'Edit'),
          confirm(c, { key: `rm-${key}`, ask: 'Remove', yes: `Remove ${visible(name)}`, run: () => c.s.change(key, { op: 'project_remove', name }) })));
    }),
    c.ui.project && !c.ui.project.old ? form(c) : !c.ui.project && h('button', { key: 'add', id: 'add-project', disabled: c.offline, on: { click: () => c.set({ project: { name: '', path: '', tests: '' } }) } }, 'Add a project'),
    status(c, 'project-new'));
}

function form(c) {
  const f = c.ui.project, key = f.old ? `project:${f.old}` : 'project-new', back = f.old ? `edit-${f.old}` : 'add-project';
  const field = (id, label, hint, tag = 'input') => h('label', { key: id }, h('span', {}, label), h(tag, { name: id, value: f[id], 'aria-label': label, 'aria-describedby': `hint-${id}`, rows: tag === 'textarea' ? 3 : null, disabled: id === 'name' && Boolean(f.old), mount: id === (f.old ? 'path' : 'name') ? (el) => el.focus() : null, autocomplete: 'off', spellcheck: 'false', on: { input: (e) => { f[id] = e.target.value; } } }), h('small', { id: `hint-${id}` }, hint));
  return h('form', { key: `form-${f.old || 'new'}`, on: { submit: async (e) => {
    e.preventDefault();
    const r = await c.s.change(key, { op: 'project_set', name: f.name.trim(), path: f.path.trim(), tests: f.tests.split('\n').map((t) => t.trim()).filter(Boolean), ...(f.old ? {} : { enabled: true }) });
    if (r?.ok) c.set({ project: null }, back);
  } } },
  field('name', 'Name', 'Lowercase letters, digits, - and _'), field('path', 'Folder', 'The full path on your computer'), field('tests', 'Test commands', 'One per line. Agents may run these without asking.', 'textarea'),
  f.old && status(c, key),
  h('div', { class: 'row' }, h('button', { class: 'main', type: 'submit', disabled: c.offline || c.s.busy.has(key) }, f.old ? 'Save project' : 'Add project'), h('button', { class: 'quiet', type: 'button', on: { click: () => c.set({ project: null }, back) } }, 'Cancel')));
}

function limits(c) {
  if (!c.st.hub) return null;
  const now = c.st.hub.limits, f = c.ui.limits || now;
  const field = (id, label, max) => h('label', { key: id }, h('span', {}, label), h('input', { type: 'number', inputmode: 'numeric', min: 1, max, required: true, value: f[id] ?? '', disabled: c.offline, on: { input: (e) => c.set({ limits: { ...now, ...c.ui.limits, [id]: e.target.value } }) } }));
  const dirty = c.ui.limits && ['runs', 'minutes'].some((k) => String(c.ui.limits[k]) !== String(now[k]));
  return section('limits', 'Limits', 'Raising a limit needs your phone. Lowering it works right away.',
    h('form', { class: 'pairfields', on: { submit: async (e) => {
      e.preventDefault();
      const r = await c.s.change('limits', { op: 'limits', runs: Number(f.runs), minutes: Number(f.minutes) });
      if (r?.ok) c.set({ limits: null });
    } } }, field('runs', 'Runs at the same time', 6), field('minutes', 'Minutes per run', 120),
    h('button', { class: 'main', type: 'submit', disabled: c.offline || !dirty || Boolean(c.pending('limits')) }, 'Save limits')), status(c, 'limits'));
}

function tools(c) {
  const names = Object.keys(c.st.clients), who = names.includes(c.ui.client) ? c.ui.client : names.includes('grok') ? 'grok' : names[0];
  const about = "What each agent may do with this computer's screen, mouse, keyboard and files through ccu.";
  if (!who) return section('tools', 'Tool rules', about, h('p', {}, 'No agent is connected to these tools yet.'));
  const client = c.st.clients[who], name = whoName(c.st, who), groups = toolsByTier(c.st), set = (key, more) => c.s.change(key, { op: 'client_rules', name: who, ...more });
  return section('tools', 'Tool rules', about,
    names.length > 1 && choice({ label: 'Agent', value: who, options: names.map((n) => [n, whoName(c.st, n)]), pick: (n) => c.set({ client: n }) }),
    h('div', { class: 'line', key: `on-${who}` }, h('span', {}, `${name} may connect`, client.expires_at && h('small', {}, `Until ${clock(client.expires_at, c.now)}`), client.loopback_only && h('small', {}, 'From this computer only')),
      toggle(c, { key: `client:${who}`, label: `${name} may connect`, on: client.enabled, flip: (on) => set(`client:${who}`, { enabled: on }) })), status(c, `client:${who}`),
    TIERS.map((t) => {
      const key = `tier:${who}:${t}`, changed = groups[t].filter((x) => toolMode(client, x) !== 'default').length;
      return h('div', { class: 'tier', key }, h('div', { class: 'line' }, h('span', {}, h('b', {}, TIER[t][0]), h('small', {}, TIER[t][1])),
        lever(c, { key, label: `${TIER[t][0]} for ${name}`, mode: tierMode(client, t), pick: (m) => set(key, { tiers: { [t]: toRule(m) } }) })), status(c, key),
      groups[t].length > 0 && h('details', {}, h('summary', {}, `${TIER[t][0]} tools`, h('small', {}, changed ? `${changed} of ${groups[t].length} set separately` : `${groups[t].length} tools`)),
        h('ul', { class: 'tools' }, groups[t].map((x) => {
          const k = `tool:${who}:${x}`, mode = toolMode(client, x);
          return h('li', { key: x }, h('code', {}, text(x)), h('select', {
            'aria-label': `${visible(x)} for ${name}`, class: mode, value: mode, disabled: c.offline || Boolean(c.pending(k)),
            // Put the server's answer back at once: the new one shows when the server confirms it.
            on: { change: (e) => { const m = e.target.value; e.target.value = mode; set(k, { tools: { [x]: toRule(m) } }); } },
          }, h('option', { value: 'default' }, 'Same as group'), Object.entries(WORD).map(([m, w]) => h('option', { value: m }, w))), status(c, k));
        }))));
    }),
    who !== 'claude-code' && confirm(c, { key: `rm-client:${who}`, ask: `Remove ${name}`, yes: `Remove ${name} and its key`, run: () => c.s.change(`client:${who}`, { op: 'client_remove', name: who }) }));
}

function reduced(c) {
  const v = c.st.hub;
  if (!v) return null;
  return section('reduced', 'Reduced protection', v.isolated ? 'Agents run in a separate account, so they can\'t reach your own files. Leave this off.' : 'Lets agents run in your own Windows or Linux account. An agent that goes wrong could then read or change anything you can, including ccu itself.',
    h('div', { class: 'line' }, h('span', {}, 'Run agents in my account'), toggle(c, { key: 'reduced', label: 'Reduced protection', on: v.reduced_protection, flip: (on) => c.s.change('reduced', { op: 'reduced_protection', on }) })), status(c, 'reduced'),
    !v.isolated && !v.reduced_protection && h('p', { class: 'why' }, 'Agents can\'t run until they have their own account, or you turn this on. ', h('a', { class: 'button', href: '#setup' }, 'Set up the account')));
}
