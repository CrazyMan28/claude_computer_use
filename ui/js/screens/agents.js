import { h } from '../dom.js';
import { addAgent, callers, draftAgent, kindsToAdd, modesFor, nameOf, needsSignIn, newAgent, pairMode, removeAgent, targets, tierMode, whoName } from '../view.js';
import { choice, confirm, lever, signal, status, text, toggle, WORD } from '../parts.js';

const slot = (a, b) => `lever-${a}-${b}`;

export default function agents(c) {
  const from = callers(c.st), to = targets(c.st);
  if (!c.st.hub) return [h('h1', {}, 'Agents'), h('p', { class: 'lead' }, 'This version of ccu has no agent hub yet. Update ccu on your computer to use it.')];
  return [
    h('h1', {}, 'Agents'),
    !c.st.hub.enabled && to.length > 0 && h('div', { class: 'banner', key: 'huboff' }, h('div', {}, h('strong', {}, 'The agent hub is off'), h('p', {}, 'Agents can\'t start or text each other until you turn it on.')), h('a', { class: 'button', href: '#access' }, 'Go to the switch')),
    to.length > 0 ? board(c, from, to) : !c.ui.agent && h('p', { class: 'lead', key: 'none' }, 'No agents are added yet. Add one, then choose who may start it.'),
    h('div', { class: 'adding', key: 'adding' },
      c.ui.agent ? form(c, from) : h('button', { key: 'add', id: 'add-agent', class: to.length ? '' : 'main', disabled: c.offline || Boolean(c.pending('agent-new')), on: { click: () => c.set({ agent: draftAgent(c.st, kindsToAdd(c.st)[0]) }) } }, 'Add an agent'),
      status(c, 'agent-new')),
    to.map((id) => agent(c, id, from)),
    grok(c, to),
  ];
}

const ABOUT = { claude: 'Works with the account you signed in with', codex: 'Each one has its own account', forge: 'Needs the Forge app to be open' };
const KIND = { claude: 'Claude Code', codex: 'Codex', forge: 'Forge' };

/** One form, one approval: the hub, the agent and who may start it. */
function form(c, from) {
  const f = c.ui.agent, off = c.offline || c.s.busy.has('agent-new') || Boolean(c.pending('agent-new')), name = f.label.trim() || newAgent(c.st, f.kind).label;
  return h('form', { key: 'form', 'aria-labelledby': 'h-add', on: { submit: async (e) => {
    e.preventDefault();
    const r = await c.s.change('agent-new', addAgent(c.st, f));
    if (!r?.ok) return;
    c.set({ agent: null }, 'add-agent');
    if (f.kind === 'codex' && !c.phone) c.s.readSetup(); // it has an account of its own to sign in to
  } } },
  h('h2', { id: 'h-add' }, 'Add an agent'),
  choice({ label: 'Kind of agent', value: f.kind, options: kindsToAdd(c.st).map((k) => [k, KIND[k], ABOUT[k]]), pick: (kind) => c.set({ agent: { ...draftAgent(c.st, kind), modes: f.modes } }) }),
  h('label', { key: 'label' }, h('span', {}, 'Name'), h('input', { 'aria-label': 'Name', 'aria-describedby': 'hint-label', value: f.label, maxlength: 40, autocomplete: 'off', spellcheck: 'false', on: { input: (e) => c.set({ agent: { ...c.ui.agent, label: e.target.value } }) } }), h('small', { id: 'hint-label' }, 'What you see here and on your phone')),
  h('div', { class: 'may' }, h('h3', {}, 'Who may start and text it'), from.map((a) => h('div', { class: 'line', key: a }, h('span', {}, whoName(c.st, a)),
    lever(c, { key: `new:${a}`, label: whoName(c.st, a), mode: f.modes[a] || 'off', modes: modesFor(a), pick: (m) => c.set({ agent: { ...c.ui.agent, modes: { ...f.modes, [a]: m } } }) })))),
  !c.st.hub.enabled && h('p', { class: 'why' }, 'This also turns the agent hub on, so agents can reach each other.'),
  h('div', { class: 'row' }, h('button', { class: 'main', type: 'submit', disabled: off }, `Add ${name}`), h('button', { class: 'quiet', type: 'button', on: { click: () => c.set({ agent: null }, 'add-agent') } }, 'Cancel')));
}

function board(c, from, to) {
  const show = (a, b) => { const el = document.getElementById(slot(a, b)); el?.scrollIntoView({ block: 'center' }); el?.querySelector('[aria-pressed="true"]')?.focus(); };
  return h('div', { class: 'board', key: 'board' },
    h('table', {}, h('caption', {}, 'Who may start and text whom', h('small', {}, 'Each row is somebody who asks. Each column is an agent they can start.')),
      h('thead', {}, h('tr', {}, h('td', {}), to.map((b) => h('th', { scope: 'col', key: b }, nameOf(c.st, b))))),
      h('tbody', {}, from.map((a) => h('tr', { key: a }, h('th', { scope: 'row' }, whoName(c.st, a)), to.map((b) => {
        const mode = pairMode(c.st, a, b);
        return h('td', { key: b }, h('button', { class: `cell${c.pending(`pair:${a}>${b}`) ? ' asked' : ''}`, 'aria-label': `${whoName(c.st, a)} to ${nameOf(c.st, b)}: ${mode}`, on: { click: () => show(a, b) } }, signal(mode, 38)));
      }))))),
    h('ul', { class: 'legend' }, [['off', "Can't"], ['ask', 'You approve each time'], ['allow', 'Goes ahead without asking']].map(([m, w]) => h('li', { key: m }, signal(m, 26), h('b', {}, WORD[m]), h('span', {}, w)))));
}

function agent(c, id, from) {
  const a = c.st.hub.agents[id], key = `agent:${id}`, can = Array.isArray(a.can) ? a.can : [], name = nameOf(c.st, id);
  return h('section', { class: 'agent', key: id, 'aria-labelledby': `h-${id}` },
    h('header', {}, h('div', {}, h('h2', { id: `h-${id}` }, name), !a.enabled && h('p', {}, 'Off, so nobody can start it')),
      toggle(c, { key, label: name, on: a.enabled, blocked: a.blocked, flip: (on) => c.s.change(key, { op: 'agent_set', name: id, enabled: on }) })),
    status(c, key), a.blocked && h('p', { class: 'why' }, text(a.blocked)),
    !c.phone && needsSignIn(a, id, c.s.setup?.items) && h('p', { class: 'why', key: 'account' }, 'Its account is not signed in. You can sign in under Setup, next to its name. ', h('a', { class: 'button', href: '#setup' }, 'Open Setup')),
    h('div', { class: 'can' }, h('h3', {}, 'What it can do'), can.length ? h('ul', {}, can.map((x, i) => h('li', { key: i }, text(x)))) : h('p', {}, a.enabled ? 'ccu has no list for this agent.' : 'Nothing while it is off.')),
    h('div', { class: 'may' }, h('h3', {}, 'Who may start and text it'), from.map((f) => {
      const k = `pair:${f}>${id}`;
      return h('div', { class: 'line', key: f }, h('span', {}, whoName(c.st, f)),
        lever(c, { key: k, id: slot(f, id), label: `${whoName(c.st, f)} to ${name}`, mode: pairMode(c.st, f, id), modes: modesFor(f), pick: (mode) => c.s.change(k, { op: 'pair_set', caller: f, target: id, mode }) }), status(c, k));
    })),
    manage(c, id, name, key));
}

function manage(c, id, name, key) {
  const f = c.ui.rename?.id === id && c.ui.rename, back = `rename-${id}`;
  if (!f) {
    return h('div', { class: 'row manage', key: 'manage' }, h('button', { class: 'quiet', id: back, disabled: c.offline || Boolean(c.pending(key)), on: { click: () => c.set({ rename: { id, label: name } }) } }, 'Rename'),
      confirm(c, { key: `rm-${key}`, ask: 'Remove', yes: `Remove ${name}`, run: () => c.s.change(key, removeAgent(c.st, id)) }));
  }
  return h('form', { class: 'manage', key: 'rename', on: { submit: async (e) => {
    e.preventDefault();
    const label = f.label.trim();
    if (!label) return;
    const r = await c.s.change(key, { op: 'agent_set', name: id, label });
    if (r?.ok) c.set({ rename: null }, back);
  } } }, h('label', {}, h('span', {}, 'Name'), h('input', { 'aria-label': 'Name', value: f.label, required: true, maxlength: 40, autocomplete: 'off', spellcheck: 'false', mount: (el) => el.select(), on: { input: (e) => { f.label = e.target.value; } } })),
  h('div', { class: 'row' }, h('button', { class: 'main', type: 'submit', disabled: c.offline || c.s.busy.has(key) }, 'Save name'), h('button', { class: 'quiet', type: 'button', on: { click: () => c.set({ rename: null }, back) } }, 'Cancel')));
}

function grok(c, to) {
  const g = c.st.clients.grok, r = c.st.remote, eyes = c.st.screen;
  const say = (mode, words) => mode !== 'off' && `${words}${mode === 'ask' ? ', if you approve each time' : ', without asking'}`;
  const can = [
    ...to.map((t) => say(pairMode(c.st, 'grok', t), `Start and text ${nameOf(c.st, t)}`)),
    eyes?.on && (eyes.level === 'control' ? 'See your screen, click and type, for a few minutes' : 'See your screen, for a few minutes'),
    ...(g?.enabled ? [say(tierMode(g, 'read'), 'Look at your screen and pages'), say(tierMode(g, 'control'), 'Click and type'), say(tierMode(g, 'dangerous'), 'Run programs and change files')] : []),
  ].filter(Boolean);
  return h('section', { class: 'agent', key: 'grok', 'aria-labelledby': 'h-grok' },
    h('header', {}, h('div', {}, h('h2', { id: 'h-grok' }, 'Grok'), h('p', {}, r?.on ? 'Remote access is on, so Grok can connect' : "Remote access is off, so Grok can't connect from the internet")),
      g && toggle(c, { key: 'client:grok', label: 'Grok', on: g.enabled, flip: (on) => c.s.change('client:grok', { op: 'client_rules', name: 'grok', enabled: on }) })),
    status(c, 'client:grok'),
    h('div', { class: 'can' }, h('h3', {}, 'What it can do'), can.length ? h('ul', {}, can.map((x) => h('li', { key: x }, x))) : h('p', {}, 'Nothing right now.')),
    h('div', { class: 'may' }, h('h3', {}, 'Who may start and text it'), h('p', {}, 'Nobody. Grok starts other agents, never the other way round.'), h('a', { class: 'button quiet', href: '#access' }, 'Change what Grok can use')));
}
