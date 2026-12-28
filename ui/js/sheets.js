// What opens over a page. One at a time, by its kind. The page under it stays exactly where it is.

import { h } from './dom.js';
import { addAgent, apart, blocked, callers, draftAgent, KINDS, kindsToAdd, modesFor, moreRules, newAgent, pairMode, rulesOf, tierMode, toolMode, toolsByTier, toRule, toSignIn, hookView } from './rules.js';
import { Cap, enc, HOOK, hm, isOwn, kindWords, nameOf, opsOf, own, preview, requestTitle, saysAll, shown, TIER, timeLeft, toolWords, visible, whoName, WORD, wrote } from './view.js';
import { btn, choices, code, copyable, field, group, note, row, said, seg, sheet, sure, switchRow, text, val } from './parts.js';
import { diffSheet, savedSheet } from './screens/run.js';
import { commandSheet, installSheet, signInButton, signInProblem } from './screens/settings.js';

const go = (c, extra) => c.mine().set(extra);
/** The change is on its way: its sheet closes once ccu took it, unless the owner went on to something else by then. */
const then = async (c, asked, focus) => { const at = c.mine(), r = await asked(); if (r?.ok) at.close(focus); return r; };

// ---- one rule

const findRule = (c, who, key) => { const { computer, messages } = rulesOf(c.st, who), { windows, background } = moreRules(c.st, who); return [...computer, ...messages, ...windows, ...background].find((x) => x.key === key); };

function rule(c, { who, key, view }) {
  const x = findRule(c, who, key), name = key.startsWith('talk:') && !key.startsWith('talk:@') ? nameOf(c.st, key.slice(5).split('>')[0]) : whoName(c.st, who);
  if (!x) return null;
  const tier = key.startsWith('tier:') && key.split(':').at(-1);
  if (view === 'tools') return tools(c, who, name, tier);
  const single = tier && toolsByTier(c.st)[tier].length > 0, set = single && apart(c.st, who, tier).length;
  return sheet(c, { id: 'rule', title: `${name}: ${x.title.charAt(0).toLowerCase()}${x.title.slice(1)}` }, h('p', {}, `${x.about}.`.replace('..', '.')),
    choices(c, { key, label: x.title, mode: x.mode, modes: x.modes, means: x.says, pick: (mode) => then(c, () => c.s.change(key, x.op(mode)), `r-${key}`) }),
    said(c, key), x.why && h('p', { class: 'note', key: 'why' }, x.why), x.needs && (c.phone && !c.pending(`hook:${x.needs.app}/${x.needs.id}`) ? h('p', { class: 'ab', key: 'where' }, `On your computer, open ccu, then ${whoName(c.st, x.needs.app)}, and turn on ${HOOK[x.needs.id]}.`) : turnOn(c, x.needs)),
    !x.modes.includes('allow') && h('p', { class: 'note', key: 'never' }, who === 'grok' ? "Allow isn't offered, because it comes in from the internet." : "Allow isn't offered, because ccu started it and the window is yours."),
    single && !c.phone && h('div', { class: 'rows' }, row({ key: 'tools', title: 'Set tools one by one', sub: set ? `${set} set separately` : 'All follow the choice above', on: () => go(c, { view: 'tools' }) })));
}

/** The way on from a rule that doesn't count because its hook is off. */
function turnOn(c, { app, id }) {
  const h0 = c.st.hooks.find((x) => x.app === app), v = hookView(h0, id), name = whoName(c.st, app);
  if (c.pending(`hook:${app}/${id}`)) return h('p', { class: 'wn', key: 'hook' }, 'You asked to turn it on. That waits for your phone.');
  return h0.found !== false && btn(`Turn on ${v.name} in ${name}`, () => showHook(c, app, v, name), { cls: 'w wide', key: 'hook', disabled: c.offline });
}

function tools(c, who, name, tier) {
  const client = c.st.clients[who], all = tierMode(client, tier);
  return sheet(c, { id: 'tools', title: `${name}: ${TIER[tier].name.toLowerCase()}` }, h('p', {}, `The group is set to ${WORD[all]}. A tool can have a rule of its own.`),
    h('ul', { class: 'tl' }, toolsByTier(c.st)[tier].map((x) => {
      const key = `tool:${who}:${x}`, mode = toolMode(client, x), words = toolWords(x), wait = c.pending(key);
      return h('li', { key: x }, h('span', { class: 'tx' }, words && Cap(words), wait ? h('span', { class: 'wn', role: 'status' }, `${wait.mode === 'default' ? 'The group' : WORD[wait.mode]} is waiting for your phone`) : [code(x), said(c, key)]), h('select', {
        'aria-label': words ? Cap(words) : visible(x), value: mode, disabled: c.offline,
        // Put the server's answer back at once: the new one shows when the server confirms it.
        on: { change: (e) => { const m = e.target.value; e.target.value = mode; c.s.change(key, { op: 'client_rules', name: who, tools: { [x]: toRule(m) } }); } },
      }, [['default', 'Same as group'], ...Object.entries(WORD)].map(([m, w]) => h('option', { value: m, disabled: wait && m !== mode && blocked(m === 'default' ? all : m, mode === 'default' ? all : mode, wait) }, w))));
    })), h('div', { class: 'acts' }, btn('Back', () => go(c, { view: null }))));
}

// ---- Grok bot's timed access

function open(c, { what }) {
  const net = what === 'remote', v = c.st[what], can = v?.can_control !== false, level = can ? c.ui.level : 'look', key = what, minutes = net ? c.ui.minutes : c.ui.screenMinutes, off = c.offline || c.st.locked || c.s.busy.has(key), p = c.pending(key);
  const body = net ? { on: true, minutes } : { on: true, level, minutes };
  return sheet(c, { id: 'open', title: net ? 'Let Grok bot in?' : 'Open your screen to Grok bot?' },
    h('p', {}, net ? 'Grok bot can come in from the internet until the time is up. Then it closes by itself.' : level === 'look' ? 'It would see everything on your screen, private messages and passwords included.' : "It could act as you in any app you're signed in to. Stay and watch. ccu blocks terminals and password managers, but can't catch everything."),
    v?.blocked ? note('blocked', '', text(v.blocked)) : [
      !net && can && seg({ label: 'What Grok bot may do', value: level, options: [['look', 'Look only'], ['control', 'Look, click and type']], disabled: off, pick: (x) => c.set({ level: x }) }),
      seg({ label: 'How long', value: minutes, options: (net ? [30, 60, 240, 480] : [5, 10, 15]).map((x) => [x, hm(x * 60)]), disabled: off, pick: (x) => c.set(net ? { minutes: x } : { screenMinutes: x }) }),
      btn(p ? 'Waiting. Press to take it back' : c.phone ? (net ? 'Let it in with your fingerprint' : 'Open it with your fingerprint') : 'Ask my phone', () => (p ? c.waits(key, p) : then(c, () => c.s.ask(key, 'POST', `/v1/${what}`, body), `sw-${key}`)), { cls: 'y wide', disabled: off })],
    said(c, key));
}

/** Where Grok finds ccu, and the ten minutes in which a new sign-in counts. The code itself is typed in a native screen on the phone. */
function signin(c) {
  const v = c.st.remote, may = v?.pairing_until > c.now;
  const out = v?.connected && sure(c, { words: 'Sign out', label: 'Sign Grok bot out', lost: 'It has to sign in again with a code before it can come back.', no: 'Keep it signed in', cls: 'r wide', run: () => c.s.ask('signout', 'POST', '/v1/remote/disconnect', {}) });
  if (!v?.on) return sheet(c, { id: 'signin', title: v?.connected ? 'Grok bot is signed in' : 'Grok bot signs in' }, h('p', {}, v?.connected ? "It is shut out now, so it can't come in. It can again once you let it in, without a new code." : 'Let Grok bot in first. Then this shows the address Grok needs.'), out, said(c, 'signout'));
  return sheet(c, { id: 'signin', title: v.connected ? 'Grok bot is signed in' : 'Grok bot signs in' },
    h('p', {}, v.connected ? 'You added this address in Grok:' : 'In Grok, add a connector with this address. Grok then shows a code to type on your phone.'), v.url && copyable(c, v.url, 'address'),
    may ? [h('p', { class: 'wn', key: 'may' }, `It can sign in now, ${timeLeft(v.pairing_until, c.now)}.`), c.phone && btn("Enter Grok bot's code", () => c.ccu.openSignIn(), { cls: 'y wide' })]
      : btn(v.connected ? 'Let it sign in again, for 10 minutes' : 'Let it sign in, for 10 minutes', () => c.s.ask('pairing', 'POST', '/v1/remote/pairing', {}), { cls: 'wide', disabled: c.offline || c.s.busy.has('pairing') }),
    out,
    said(c, 'pairing'), said(c, 'signout'));
}

// ---- requests

const typed = ['tool', 'window_tool', 'hook_on', 'hook_off']; // what these say is a command or a file, not a sentence
/** The message in a box of its own, with whose words it is above it. */
const message = (c, r, words) => [h('p', { class: 'by', key: 'by' }, wrote(c.st, r)), h(typed.includes(r.kind) ? 'pre' : 'p', { class: 'box', key: 'box', tabindex: '0' }, text(words)),
  shown(words).some((p) => p.hidden) && h('p', { class: 'note', key: 'odd' }, 'This has hidden characters or long gaps. They are marked in yellow.')];

/** Everything that waits, on the computer. It can say no, and only the phone can say yes. One that ended keeps its place. */
function waits(c) {
  const list = c.ui.kept;
  return sheet(c, { id: 'waits', title: c.waiting.length ? `${c.waiting.length} waiting on your phone` : 'Nothing is waiting for you', wide: true }, h('p', {}, 'Approve on your phone. Here you can only say no.'),
    h('ul', { class: 'asks' }, list.map((r) => {
      const title = requestTitle(c.st, r), said0 = !saysAll(c.st, r) && preview(r), key = `deny:${r.id}`, no = isOwn(r) ? 'Cancel' : 'Deny', over = !c.waiting.some((x) => x.id === r.id);
      return h('li', { key: r.id, 'data-id': r.id }, h('h3', {}, title), h('p', { class: 'sb' }, [kindWords(r), over ? 'Not waiting any more' : timeLeft(r.expires, c.now)].filter(Boolean).join(', ')),
        said0?.project && h('p', { class: 'sb' }, 'Folder ', text(said0.project)), said0?.message && message(c, r, said0.message),
        !over && btn(no, () => c.deny(r), { 'aria-label': `${no}: ${title}`, disabled: c.offline || c.s.busy.has(key) }), said(c, key));
    })));
}

// ---- hooks

/** The exact lines first. They come from the server, which is also what will write them. */
export async function showHook(c, app, v, name) {
  c.open({ kind: 'hook', app, v, name });
  const at = c.mine(), r = await c.s.call('GET', `/v1/hooks/${enc(app)}/${enc(v.id)}`);
  at.set(r.ok ? { file: r.body.file, entry: r.body.entry } : { problem: r.body.error || "Can't reach ccu." });
}
function hook(c, { app, v, name, file, entry, problem }) {
  const key = `hook:${app}/${v.id}`, repair = v.state === 'bad';
  return sheet(c, { id: 'hook', title: `${repair ? 'Repair' : 'Turn on'} ${v.name} in ${name}?`, wide: true },
    problem ? h('p', { class: 'note bad', role: 'alert' }, text(problem)) : !file ? h('p', { role: 'status' }, 'Reading the file') : [
      h('p', {}, repair ? "ccu's lines in this file are not what they should be now. ccu puts these in their place:" : `ccu adds this to ${name}'s own file:`),
      h('code', {}, text(file)), h('pre', { tabindex: '0', 'aria-label': 'What is added' }, text(entry)),
      h('p', {}, `The rest of the file stays as it is.${app === 'codex' ? ' After you approve, type /hooks in Codex and trust it, or Codex won\'t run it.' : ''}`),
      btn('Ask my phone', () => then(c, () => c.s.ask(key, 'POST', '/v1/hooks', { app, hook: v.id, on: true }), `sw-${key}`), { cls: 'w wide', disabled: c.offline || c.s.busy.has(key) })], said(c, key));
}

// ---- the agents ccu starts

const CAN = { claude: (c) => (c.st.hub?.isolated ? 'It has a sign-in of its own, not the one you use.' : 'It uses your own sign-in.'), codex: () => 'Each Codex has a sign-in of its own.', forge: () => 'Forge has to be open. It works in your real folder.' };

function agent(c, { id, label }) {
  const a = own(c.st.hub?.agents, id), key = `agent:${id}`, name = nameOf(c.st, id), can = Array.isArray(a?.can) ? a.can : [], typedName = label ?? a?.label ?? '';
  if (!a) return null;
  const who = a.kind === 'claude' ? 'claude' : id, sign = !c.phone && a.kind !== 'forge' && toSignIn(c.st).includes(who);
  return sheet(c, { id: 'agent', title: name, wide: true },
    h('div', { class: 'rows' }, sign && row({ key: 'sign', title: 'Needs you to sign in', sub: c.st.hub.isolated ? 'A window opens for it. It has a sign-in of its own' : 'Your browser opens for it. It has a sign-in of its own' }, signInButton(c, who)), switchRow(c, { key: 'on', title: 'Can be messaged', sub: a.enabled ? 'On' : 'Off, so nobody can message it' }, { key, label: `${name} can be messaged`, on: a.enabled, flip: (on) => c.s.change(key, { op: 'agent_set', name: id, enabled: on }) })),
    said(c, key), sign && signInProblem(c, who), a.blocked && note('blocked', 'bad', text(a.blocked)),
    group('from', 'Who may message it', null, callers(c.st).map((w) => { const k = `pair:${w}>${id}`; return row({ key: w, title: whoName(c.st, w) === name ? `Another ${name}` : whoName(c.st, w), on: () => c.open({ kind: 'rule', who: w, key: k, from: { kind: 'agent', id } }) }, val(pairMode(c.st, w, id), c.pending(k))); })),
    can.length > 0 && h('div', { class: 'grp', key: 'can' }, h('h3', {}, 'What it can do'), h('ul', { class: 'plain' }, can.map((x, i) => h('li', { key: i }, text(x))))),
    h('form', { class: 'line', key: 'name', on: { submit: async (e) => { e.preventDefault(); if (typedName.trim()) { const at = c.mine(), r = await c.s.change(`name:${id}`, { op: 'agent_set', name: id, label: typedName.trim() }); if (r?.ok) { at.set({ label: undefined }); c.say('Saved'); } } } } },
      field({ id: 'rename', label: 'Name', value: typedName, maxlength: 40, required: true, on: { input: (e) => go(c, { label: e.target.value }) } }), btn('Save', null, { type: 'submit', on: {}, disabled: c.offline || typedName.trim() === a.label || !typedName.trim() })), said(c, `name:${id}`),
    sure(c, { words: `Remove ${name}`, label: `Remove ${name}`, lost: `${name} is removed, and so are the rules for who may message it.`, cls: 'r wide', run: () => c.s.change(`rm:${id}`, { op: 'agent_remove', name: id }) }));
}

/** One form, one approval: messages between agents, the agent and who may message it. */
export const startAgent = (c, kind) => c.open({ kind: 'add', form: draftAgent(c.st, kind) });
function add(c, { form: f }) {
  const key = `agent-new:${f.kind}`, set = (more) => go(c, { form: { ...c.ui.sheet.form, ...more } }), name = f.label.trim() || newAgent(c.st, f.kind).label, others = kindsToAdd(c.st), p = c.pending(key);
  return sheet(c, { id: 'add', title: `Add ${/^[AEIOU]/.test(KINDS[f.kind]) ? 'an' : 'a'} ${KINDS[f.kind]} that can be messaged`, wide: true }, h('p', {}, `ccu starts it when another agent messages it. ${CAN[f.kind](c)}`),
    h('form', { class: 'form', key: 'form', on: { submit: (e) => { e.preventDefault(); then(c, () => c.s.change(key, addAgent(c.st, f)), 'add-agent'); } } },
    others.length > 1 && seg({ label: 'Kind of agent', value: f.kind, options: others.map((k) => [k, KINDS[k]]), pick: (k) => set({ ...draftAgent(c.st, k), modes: f.modes }) }),
    field({ id: 'label', label: 'Name', hint: 'What you see here and on your phone', value: f.label, maxlength: 40, on: { input: (e) => set({ label: e.target.value }) } }),
    h('div', { class: 'grp' }, h('h3', {}, 'Who may message it'), h('div', { class: 'rows' }, callers(c.st).map((a) => row({ key: a, title: whoName(c.st, a), cls: 'wrap' }, seg({ label: whoName(c.st, a), value: f.modes[a] || 'off', options: modesFor(a).map((m) => [m, WORD[m]]), pick: (m) => set({ modes: { ...f.modes, [a]: m } }) }))))),
    !c.st.hub.enabled && h('p', { class: 'note' }, 'This also turns on messages between agents.'),
    btn(p ? 'Waiting for your phone' : c.phone ? `Add ${name}` : `Ask my phone to add ${name}`, null, { type: 'submit', on: {}, cls: 'w wide', disabled: c.offline || c.s.busy.has(key) || Boolean(p) }), said(c, key)));
}

// ---- folders

/** The owner picks a folder in the computer's own window, so nobody has to type a path. */
export async function pickFolder(c) {
  const r = await c.s.call('POST', '/host/folder', {});
  if (!r.ok) return c.say(r.body.error || "The folder window didn't open.");
  return r.body.path ? r.body : null;
}
/** A name that is free, because one that is taken would put this folder in the place of the other. */
const unused = (c, name) => { let x = name; for (let n = 2; own(c.st.hub.projects, x); n++) x = `${name}-${n}`; return x; };
export async function addFolder(c) {
  const f = await pickFolder(c);
  if (f) c.open({ kind: 'folder', form: { name: unused(c, f.name), path: f.path, problem: f.problem, tests: '' } });
}
export const editFolder = (c, name) => { const p = c.st.hub.projects[name]; c.open({ kind: 'folder', form: { old: name, name, path: p.path || '', tests: (p.tests || []).join('\n') } }); };
function folder(c, { form: f }) {
  const key = f.old ? `folder:${f.old}` : 'project-new', set = (more) => go(c, { form: { ...c.ui.sheet.form, ...more } }), taken = !f.old && Boolean(own(c.st.hub.projects, f.name.trim())), p = c.pending(key), any = Boolean(c.st.hub.any_folder);
  const asked = p && f.old && opsOf(c.waiting.find((r) => r.id === p.id) || {}).find((o) => o.op === 'project_set')?.tests;
  return sheet(c, { id: 'folder', title: f.old ? visible(f.old) : 'Add this folder?', wide: true },
    h('form', { class: 'form', key: 'form', on: { submit: (e) => {
      e.preventDefault();
      if (p) return c.waits(key, p);
      then(c, () => c.s.change(key, { op: 'project_set', name: f.name.trim(), path: f.path, tests: f.tests.split('\n').map((t) => t.trim()).filter(Boolean), ...(f.old ? {} : { enabled: true }) }), f.old ? `folder-${f.old}` : 'add-folder');
    } } },
    h('div', { class: 'rows' }, row({ key: 'path', title: 'Folder', sub: code(f.path) }, btn('Change', async () => { const x = await pickFolder(c); if (x) set({ path: x.path, problem: x.problem, ...(f.old ? {} : { name: unused(c, x.name) }) }); }))),
    f.problem && note('problem', 'bad', text(f.problem), ". Agents work on a copy that Git makes, so it has to be a Git project with a commit."),
    !f.old && field({ id: 'name', label: 'Name', hint: 'Lowercase letters, digits, - and _', value: f.name, on: { input: (e) => set({ name: e.target.value }) } }), taken && note('taken', 'bad', 'There is already a folder with this name. Give this one another name.'),
    field({ id: 'tests', label: 'Commands agents may run here without asking', hint: 'One per line, for example: npm test. Leave it empty to be asked.', tag: 'textarea', rows: 3, value: f.tests, on: { input: (e) => set({ tests: e.target.value }) } }), Array.isArray(asked) && h('p', { class: 'wn', key: 'asked' }, 'You asked for these. They wait for your phone: ', code(asked.join(', '))),
    btn(p ? 'Waiting. Press to take it back' : f.old ? 'Save' : 'Ask my phone', null, { type: 'submit', on: {}, cls: 'w wide', disabled: c.offline || c.s.busy.has(key) || (!p && (Boolean(f.problem) || taken || !f.name.trim())) }), said(c, key)),
    f.old && any && !c.st.hub.projects[f.old]?.enabled && note('stays', '', 'This one is off, and it stays on the list. It keeps agents out of this folder while they may pick any other.'),
    f.old && !(any && !c.st.hub.projects[f.old]?.enabled) && sure(c, { words: `Remove ${visible(f.old)}`, label: `Remove ${visible(f.old)}`, lost: any ? 'Agents can still pick it, because they may pick any of your Git projects. To keep them out, switch it off instead.' : `Agents can't work in ${visible(f.old)} any more. The folder itself stays.`, cls: 'r wide', run: () => c.s.change(`rm:${key}`, { op: 'project_remove', name: f.old }) }));
}

// ---- the rest

/** Forge's key, shown once to paste. */
export const forgeShows = (c) => c.ui.sheet?.kind === 'forge';
const forge = (c, { url, token }) => sheet(c, { id: 'forge', title: 'Paste both of these into Forge', wide: true }, h('p', {}, 'In Forge, open Settings, Connectors, and add one. The key is shown only this once, and works after you approve it on your phone.'),
  c.safe && [copyable(c, url, 'address'), copyable(c, token, 'key')], btn('I have pasted both', () => c.close(), { cls: 'w wide' }));

const log = (c, { title, sub, when, more }) => sheet(c, { id: 'log', title, wide: true }, h('p', {}, [when, sub].filter(Boolean).join('. ')), more && h('pre', { tabindex: '0', 'aria-label': 'Details' }, text(more)));

/** The safe answer comes first and has the focus. */
const really = (c, { title, lost, no, yes, run }) => sheet(c, { id: 'sure', title }, h('p', {}, lost), h('div', { class: 'acts' }, btn(no, () => c.close(), { autofocus: true }), btn(yes, () => { c.ui.sheet.from = null; c.close(); run(); }, { cls: 'x', disabled: c.offline })));

function stop(c, { problem, going }) {
  // That it failed is said in any case, also when the owner closed this meanwhile.
  const run = async () => {
    const at = c.mine();
    at.set({ going: true, problem: null });
    const r = await c.s.stopAll();
    if (r.ok) at.close('stop'); else if (at.here()) at.set({ going: false, problem: r.text }); else c.open({ kind: 'stop', problem: r.text });
  };
  return sheet(c, { id: 'stop', title: 'Stop everything?' },
    h('p', {}, "Every agent that ccu started stops, waiting requests are cancelled, and Grok bot can't come in."), h('p', {}, "Your open Claude Code and Codex windows that ask ccu before they use a tool can't use any either."),
    h('p', {}, h('b', {}, c.st && !c.st.phones.length ? 'Only a phone can unlock it, and none is paired yet. You would have to pair one first.' : 'Only your phone can unlock it.')),
    h('div', { class: 'acts' }, btn('Go back', () => c.close()), btn(going ? 'Stopping' : 'Stop everything now', run, { cls: 'x', disabled: going, autofocus: true })), problem && h('p', { class: 'note bad', role: 'alert' }, text(problem)));
}

/** Hooks that other tools put there. */
const others = (c, { app }) => { const h0 = c.st.hooks?.find((x) => x.app === app); return h0 && sheet(c, { id: 'others', title: `Hooks in ${whoName(c.st, app)}`, wide: true }, h('p', {}, 'From other tools. ccu shows these and never changes them.'), h('ul', { class: 'plain' }, h0.others.map((o, i) => h('li', { key: i }, text(o.name), o.events.length > 0 && [' ', h('span', { class: 'ev' }, o.events.map((e, k) => [k > 0 && ', ', text(e)]))]))), h('p', {}, 'They are in ', code(h0.file))); };

const KIND = { rule, open, signin, waits, hook, others, agent, add, folder, forge, log, diff: diffSheet, saved: savedSheet, install: installSheet, command: commandSheet, sure: really, stop };
export const draw = (c) => { const s = c.ui.sheet; return s && KIND[s.kind](c, s); };
