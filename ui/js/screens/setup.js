import { h } from '../dom.js';
import { addAgent, callers, draftAgent, kindsToAdd, modesFor, newAgent, steps as first, targets, toolView } from '../rules.js';
import { nameOf, visible, whoName } from '../view.js';
import { confirm, copyable, group, icon, modes, note, row, status, text, toggle } from '../parts.js';
import { agentRow, connecting, field, forgeKey, hubRow, KIND_ABOUT, kindName, projects, tooOld } from '../pieces.js';

export default function setup(c) {
  return [steps(c), h('div', { class: 'two', key: 'cols' },
    h('div', { class: 'cl' }, agents(c), connect(c), projects(c)),
    h('div', { class: 'cl' }, found(c), account(c), app(c)))];
}

function steps(c) {
  const all = first(c.st), next = all.find((x) => !x.done), some = targets(c.st).length > 0;
  if (!next) return null;
  const go = (words, click, main) => h('button', { class: `btn sm${main ? ' w' : ''}`, on: { click } }, words), to = (words, href) => h('a', { class: 'btn sm', href }, words);
  const act = {
    phone: () => h('a', { class: 'btn sm w', href: '#phones' }, 'Pair a phone'),
    account: () => [h('p', {}, 'Open a terminal as administrator and run:'), copyable(c, 'ccu isolate', 'command')],
    agents: () => (some ? h('p', {}, 'Turn one on, just below.') : go('Add an agent', () => start(c, kindsToAdd(c.st)[0]))),
    project: () => go('Add a project', () => c.set({ project: { name: '', path: '', tests: '' } })),
    pairs: () => some && to('Choose', '#permissions'),
  };
  return group('steps', 'First steps', 'What ccu needs before agents can work together. This goes away when all of it is done.',
    h('ol', { class: 'st one' }, all.map((x) => h('li', { key: x.id, class: x.done ? 'done' : null }, h('div', {}, h('b', {}, x.title, x.done && ': done'), !x.done && [h('p', {}, x.about), act[x.id]()])))));
}

// ---- agents that can be messaged

/** Opens the form, and brings it into view: its button may be far from it. */
const start = (c, kind) => c.set({ agent: draftAgent(c.st, kind) }, 'new-agent');

function agents(c) {
  const all = targets(c.st);
  if (!c.st.hub) return group('agents', 'Agents that can be messaged', null, tooOld('old', 'agent hub'));
  return group('agents', 'Agents that can be messaged', 'ccu starts these when another agent messages them.', hubRow(c),
    all.map((id) => agentRow(c, id, manage(c, id, nameOf(c.st, id), `agent:${id}`))),
    c.ui.agent ? form(c) : row({ key: 'add', title: all.length ? 'Another agent' : 'No agents yet', sub: all.length ? null : 'Add one, then choose who may message it.', under: status(c, 'agent-new') },
      h('button', { id: 'add-agent', class: 'btn sm', disabled: c.offline || Boolean(c.pending('agent-new')), on: { click: () => start(c, kindsToAdd(c.st)[0]) } }, 'Add an agent')));
}

/** One form, one approval: the hub, the agent and who may message it. */
function form(c) {
  const f = c.ui.agent, off = c.offline || c.s.busy.has('agent-new') || Boolean(c.pending('agent-new')), name = f.label.trim() || newAgent(c.st, f.kind).label, set = (more) => c.set({ agent: { ...c.ui.agent, ...more } });
  return h('form', { class: 'form', key: 'form', 'aria-labelledby': 'h-add', on: { submit: async (e) => {
    e.preventDefault();
    const r = await c.s.change('agent-new', addAgent(c.st, f));
    if (!r?.ok) return;
    c.set({ agent: null }, 'add-agent');
    if (f.kind === 'codex') c.s.readSetup(); // it has an account of its own to sign in to
  } } },
  h('h3', { id: 'h-add' }, 'Add an agent'),
  h('div', { class: 'kinds', role: 'group', 'aria-label': 'Kind of agent' }, kindsToAdd(c.st).map((k) => h('button', { key: k, 'aria-pressed': String(k === f.kind), on: { click: () => set({ ...draftAgent(c.st, k), modes: f.modes }) } }, h('b', {}, kindName(k)), h('small', {}, KIND_ABOUT[k])))),
  field({ id: 'label', label: 'Name', hint: 'What you see here and on your phone', value: f.label, maxlength: 40, on: { input: (e) => set({ label: e.target.value }) } }),
  h('div', {}, h('h3', {}, 'Who may message it'), callers(c.st).map((a) => row({ key: a, title: whoName(c.st, a), wrap: true },
    modes(c, { label: whoName(c.st, a), mode: f.modes[a] || 'off', modes: modesFor(a), pick: (m) => set({ modes: { ...f.modes, [a]: m } }) })))),
  !c.st.hub.enabled && h('p', { class: 'note' }, 'This also turns the agent hub on, so agents can message each other.'), status(c, 'agent-new'),
  h('div', { class: 'acts' }, h('button', { id: 'new-agent', class: 'btn w', type: 'submit', disabled: off }, `Add ${name}`), h('button', { class: 'btn', on: { click: () => c.set({ agent: null }, 'add-agent') } }, 'Cancel')));
}

function manage(c, id, name, key) {
  const f = c.ui.rename?.id === id && c.ui.rename, back = `rename-${id}`;
  if (!f) {
    return h('div', { class: 'acts', key: 'manage' }, h('button', { class: 'btn sm', id: back, 'aria-label': `Rename ${name}`, disabled: c.offline || Boolean(c.pending(key)), on: { click: () => c.set({ rename: { id, label: name } }) } }, 'Rename'),
      confirm(c, { key: `rm-${key}`, ask: 'Remove', label: `Remove ${name}`, yes: `Remove ${name}`, run: () => c.s.change(key, { op: 'agent_remove', name: id }) }));
  }
  return h('form', { class: 'form', key: 'rename', 'aria-label': `Rename ${name}`, on: { submit: async (e) => {
    e.preventDefault();
    const label = f.label.trim();
    if (!label) return;
    const r = await c.s.change(key, { op: 'agent_set', name: id, label });
    if (r?.ok) c.set({ rename: null }, back);
  } } }, field({ id: 'rename', label: 'Name', value: f.label, required: true, maxlength: 40, mount: (el) => el.select(), on: { input: (e) => { f.label = e.target.value; } } }),
  h('div', { class: 'acts' }, h('button', { class: 'btn sm w', type: 'submit', disabled: c.offline || c.s.busy.has(key) }, 'Save name'), h('button', { class: 'btn sm', on: { click: () => c.set({ rename: null }, back) } }, 'Cancel')));
}

// ---- agents that connect to ccu themselves

function connect(c) {
  return c.st.connect.length > 0 && group('connect', 'Connect Codex and Forge', "Connecting one lets it ask ccu to message others. It may do nothing until you say so.", c.st.connect.map((x) => [
    row({ key: x.name, title: text(x.label || x.name), sub: x.connected ? 'Connected' : x.found ? 'Not connected' : 'Not on this computer', under: status(c, `connect:${x.name}`) }, connecting(c, x)), forgeKey(c, x.name)]));
}

// ---- what is on this computer

function found(c) {
  const v = c.s.setup, items = v?.items || [], spare = items.filter((i) => toolView(c.st, i).optional);
  return group('tools', 'On this computer', 'What ccu found here. Installing runs only the command shown.',
    v?.error && note('error', 'bad', text(v.error)), !v && note('reading', '', 'Looking at what is here'),
    items.filter((i) => !spare.includes(i)).map((i) => tool(c, v, i)),
    spare.length > 0 && h('p', { class: 'ab', key: 'spare' }, `Not on this computer: ${spare.map((i) => visible(i.name)).join(', ')}.`));
}

function tool(c, v, i) {
  const actions = Array.isArray(i.actions) ? i.actions : [], busy = i.busy || (v.busy && actions.some((a) => a.id === v.busy)), t = toolView(c.st, i);
  const result = i.last_result && (typeof i.last_result === 'object' ? i.last_result.text || i.last_result.detail || i.last_result.error : i.last_result);
  const run = async (a) => { await c.s.ask(`setup:${a.id}`, 'POST', `/v1/setup/${encodeURIComponent(a.id)}`); c.s.readSetup(); };
  return h('div', { class: 'agent', key: i.id }, row({ key: 'is', title: text(i.name), lead: h('span', { class: `hi ${t.state}`, 'aria-hidden': 'true' }, icon(t.state)), sub: [t.facts.join('. '), '.', t.words && [' ', text(t.words)]],
    under: busy ? note('busy', '', 'Working on it') : result && note('result', '', text(result)) },
  t.add && h('button', { class: 'btn sm', 'aria-label': `Add ${visible(i.name)} to ccu`, on: { click: () => start(c, t.add) } }, 'Add to ccu')),
  t.command && copyable(c, t.command, 'command'),
  actions.map((a) => h('div', { key: a.id }, h('div', { class: 'fact' }, a.command && h('code', { class: 'addr' }, text(a.command)),
    h('button', { class: 'btn', 'aria-label': `${visible(a.label)}: ${visible(i.name)}`, disabled: c.offline || Boolean(busy) || c.s.busy.has(`setup:${a.id}`), on: { click: () => run(a) } }, text(a.label))), status(c, `setup:${a.id}`))));
}

function account(c) {
  const v = c.st.hub;
  if (!v) return null;
  return group('account', 'Where agents run', null,
    row({ key: 'own', title: 'An account of their own', sub: v.isolated ? "On. Agents can't reach your own files." : "Not set up, so agents can't be kept out of your own files." }),
    !v.isolated && [h('p', { class: 'ab', key: 'how' }, 'To set it up, open a terminal as administrator and run:'), copyable(c, 'ccu isolate', 'command')],
    row({ key: 'reduced', title: 'Reduced protection', sub: [v.reduced_protection ? 'On. ' : 'Off. ', v.isolated ? 'Agents have their own account, so leave this off.' : 'It lets agents run in your account. One that goes wrong could then read or change anything you can, including ccu itself.'], under: [status(c, 'reduced'),
      !v.isolated && !v.reduced_protection && note('stuck', '', "Agents can't run until they have their own account, or you turn this on.")] },
    toggle(c, { key: 'reduced', label: 'Reduced protection', on: v.reduced_protection, flip: (on) => c.s.change('reduced', { op: 'reduced_protection', on }) })));
}

function app(c) {
  return group('app', 'This app', 'Closing the window keeps it running next to the clock, so you still hear about requests.',
    c.ui.login !== null && row({ key: 'login', title: 'Open when I sign in to this computer', sub: c.ui.login ? 'On' : 'Off', under: status(c, 'login') }, toggle(c, { key: 'login', label: 'Open when I sign in to this computer', on: c.ui.login, flip: async (on) => {
      const r = await c.s.ask('login', 'POST', '/host/login-item', { on });
      if (r?.ok) c.set({ login: Boolean(r.body.on) });
    } })), h('p', { class: 'ab', key: 'version' }, 'ccu ', text(c.st.computer.version || 'version unknown')));
}
