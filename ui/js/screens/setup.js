// The first start: one question at a time, and nothing else on the screen. What
// is still missing comes from the server, so it goes on by itself, also when
// Claude or the ccu command does a step.

import { h } from '../dom.js';
import { missing, pairMode, sentence, targets, toSignIn } from '../rules.js';
import { own, toName } from '../view.js';
import { btn, code, note, row, said, text, tick, toggle } from '../parts.js';
import { pickFolder } from '../sheets.js';
import { added, paired, pairing } from './phones.js';
import { agentName, claudeKey, isolateButton, isolateProblem, isolating, noClaude, openClaude, WINDOWS } from './settings.js';

const PARTS = ['phone', 'agent', 'account'];
const step = (key, title, about, ...more) => h('section', { class: 'step', key, 'aria-labelledby': 'step' }, h('h1', { id: 'step' }, title), about && h('p', { class: 'lead' }, about), more);

export default function setup(c) {
  const now = added(c);
  // Stopped: the page looks like any other then, with the way out at its top. Only a phone can unlock, so one can still be paired.
  if (c.st.locked) return missing(c.st).includes('phone') ? h('section', { class: 'grp', key: 'phone' }, h('h2', {}, 'Pair your phone'), pairing(c)) : [h('p', { class: 'lead', key: 'stopped' }, 'The setup goes on once you unlock ccu.'), now && paired(c, now)];
  const [next] = missing(c.st), at = next === 'signin' ? 2 : next ? PARTS.indexOf(next) : 3, waits = next === 'agent' && c.pending('team');
  return h('div', { class: 'wizard' },
    h('div', { class: 'prog', role: 'progressbar', 'aria-label': 'Setup', 'aria-valuemin': 0, 'aria-valuemax': 3, 'aria-valuenow': at }, PARTS.map((x, i) => h('i', { key: x, class: i < at ? 'd' : null }))),
    waits ? approve(c, waits) : next && byClaude(c, next, at) ? claude(c, at, next) : { phone, agent: team, account, signin }[next]?.(c) || ready(c), now && paired(c, now));
}

// ---- Claude does it, or the owner step by step

/** `hand` is true once the owner chose to do it by hand, or the one step that a command opened the app for.
    What comes after the questions is a single press, so that is shown as it is unless Claude is at it. */
const byClaude = (c, next, at) => c.ui.hand !== true && c.ui.hand !== next && (at < 2 || Boolean(c.s.setup?.open));
const TODO = ['Pair your phone', 'Choose who works together', 'Give agents an account of their own'];
function claude(c, at, next) {
  const open = Boolean(c.s.setup?.open);
  return step(open ? 'opened' : 'claude', open ? 'Go on in Claude Code' : 'Let Claude set it up',
    open ? 'Answer its questions in the window that opened. If it first asks whether you trust the folder, choose Yes with the arrow keys, because No may be marked. It is an empty folder that ccu made.' : 'Claude Code opens and asks you a few questions. Then it connects your agents with each other. You approve it on your phone.',
    open && h('div', { class: 'rows', key: 'todo' }, TODO.map((title, i) => row({ key: i, title: next === 'signin' && i === at ? 'Sign in to your agents' : title, sub: i < at ? 'Done' : i === at ? 'Now' : 'Later' }))),
    h('div', { class: 'fin' }, !open && btn('Set up with Claude', () => openClaude(c), { cls: 'y', disabled: c.offline || c.s.busy.has(claudeKey) }), btn('Do it by hand', () => c.set({ hand: true }))),
    said(c, claudeKey), noClaude(c));
}

const phone = (c) => step('phone', 'Pair your phone', 'It says yes or no to your agents, with your fingerprint.', pairing(c));

// ---- whom Claude Code may message, and where

const OFFER = [['codex', 'Codex'], ['claude', 'Another Claude Code']];
function team(c) {
  const items = c.s.setup?.items, there = (k) => items?.find((i) => i.id === k)?.found, picked = c.ui.picked || { codex: there('codex') !== false, claude: there('codex') === false }, f = c.ui.folder;
  const kinds = OFFER.map(([k]) => k).filter((k) => picked[k] && there(k) !== false);
  const go = async () => { const r = await c.s.ask('team', 'POST', '/v1/team', { kinds, folder: f.path }); if (r?.ok) c.s.refresh(); };
  const choose = async () => { const x = await pickFolder(c); if (x) c.set({ folder: x }); };
  const none = items && OFFER.every(([k]) => there(k) === false);
  return step('agent', 'Who may Claude Code message?', 'ccu starts it in the background, on a copy of your folder. You approve each message.',
    h('div', { class: 'rows', key: 'who' }, OFFER.map(([k, name]) => row({ key: k, title: name, sub: there(k) === false ? 'Not installed on this computer' : 'You sign in to it in the last step' }, toggle(c, { key: `pick-${k}`, label: name, on: Boolean(picked[k]) && there(k) !== false, off: there(k) === false, flip: (on) => c.set({ picked: { ...picked, [k]: on } }) })))),
    h('div', { class: 'rows', key: 'where' }, row({ key: 'folder', title: 'Folder', sub: f ? (f.problem ? h('span', { class: 'bad' }, text(f.problem)) : code(f.path)) : 'Where it may work. It has to be a Git project' }, btn(f ? 'Change' : 'Choose', choose, { 'aria-label': f ? 'Change the folder' : 'Choose a folder' }))),
    h('div', { class: 'fin' }, btn('Ask my phone', go, { cls: 'y', disabled: c.offline || !kinds.length || !f || Boolean(f.problem) || c.s.busy.has('team') }), h('p', { class: 'sb' }, 'One fingerprint for all of it')), said(c, 'team'),
    none && note('none', '', 'Neither of them is on this computer. Install one of them first. ', h('a', { href: '#settings/tools' }, 'See your tools')));
}
const approve = (c, p) => step('approve', 'Approve it on your phone', 'It shows everything you just chose.', h('div', { class: 'fin' }, btn(c.ui.hand === true ? 'Change it' : 'Take it back', () => c.waits('team', p), { disabled: c.offline || c.s.busy.has('team') }), h('p', { class: 'wn' }, 'Waiting for your phone')));

// ---- an account of their own

const account = (c) => step('account', 'Keep them out of your files', `Agents get ${WINDOWS ? 'a Windows' : 'an'} account of their own. ${WINDOWS ? 'Windows' : 'Your computer'} asks you once. This takes a few minutes, and then a window opens to sign in.`,
  h('div', { class: 'fin' }, isolateButton(c), isolating(c) && h('p', { class: 'wn' }, 'Working on it')), isolateProblem(c));
const signin = (c) => step('signin', 'Sign in to your agents', 'They use accounts of their own on this computer, so they need a sign-in of their own.',
  h('div', { class: 'rows', key: 'who' }, toSignIn(c.st).map((a) => row({ key: a, title: agentName(c, a), sub: 'A window opens for it' }, isolateButton(c, 'Sign in', a)))), isolateProblem(c));

function ready(c) {
  const may = targets(c.st).filter((t) => own(c.st.hub.agents, t)?.enabled && pairMode(c.st, 'claude-code', t) !== 'off'), of = (kind) => may.find((t) => c.st.hub.agents[t].kind === kind), who = of('codex') || of('claude') || may[0];
  return step('ready', 'ccu is ready', who ? `Open a new Claude Code window and type “ask ${toName(c.st, 'claude-code', who)} to say hello”.${pairMode(c.st, 'claude-code', who) === 'ask' ? ' Your phone asks you first.' : ''}` : `${sentence(c.st, 'claude-code', c.now)} You can change that on its page.`,
    h('div', { class: 'fin' }, h('a', { class: 'btn y', href: '#home' }, 'Open ccu')), h('div', { class: 'mark', key: 'mark' }, tick()));
}
