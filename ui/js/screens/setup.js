// The first start: one question at a time, and nothing else on the screen. What
// is still missing comes from the server, so it goes on by itself, also when
// Claude or the ccu command does a step.

import { h } from '../dom.js';
import { missing, pairMode, sentence, targets, toSignIn } from '../rules.js';
import { own, toName } from '../view.js';
import { btn, note, row, said, seg, tick, toggle, waitWords } from '../parts.js';
import { added, paired, pairing } from './phones.js';
import { agentName, claudeKey, isolateButton, isolateProblem, isolating, noClaude, openClaude, SEPARATE, signInButton, signInProblem, WINDOWS } from './settings.js';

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
const TODO = ['Pair your phone', 'Choose who works together', 'Sign in to your agents'];
function claude(c, at, next) {
  const open = Boolean(c.s.setup?.open);
  return step(open ? 'opened' : 'claude', open ? 'Go on in Claude Code' : 'Let Claude set it up',
    open ? 'Answer its questions in the window that opened. If it first asks whether you trust the folder, choose Yes with the arrow keys, because No may be marked. It is an empty folder that ccu made.' : 'Claude Code opens and asks you three things: which agents should work together, whether they ask you before each message, and whether they run as you or as a separate user. You approve it on your phone.',
    open && h('div', { class: 'rows', key: 'todo' }, TODO.map((title, i) => row({ key: i, title: next === 'account' && i === at ? 'Get your agents ready' : title, sub: i < at ? 'Done' : i === at ? 'Now' : 'Later' }))),
    h('div', { class: 'fin' }, !open && btn('Set up with Claude', () => openClaude(c), { cls: 'y', disabled: c.offline || c.s.busy.has(claudeKey) }), btn('Do it by hand', () => c.set({ hand: true }))),
    said(c, claudeKey), noClaude(c));
}

const phone = (c) => step('phone', 'Pair your phone', 'It says yes or no to your agents, with your fingerprint.', pairing(c));

// ---- whom Claude Code may start and message

const OFFER = [['codex', 'Codex'], ['claude', 'Another Claude Code']];
const RUNS = { me: 'The simplest. They could read and change your files.', separate: `They can't open your files. ${WINDOWS ? 'Windows' : 'Your computer'} asks you once, and you sign in to each of them again.` };
/** Nobody is asked who has a separate user already, also when an update of ccu means that it has to be renewed. */
const runAs = (c) => (c.st.hub?.isolated || c.st.hub?.renew ? undefined : c.ui.runAs || 'me');
function team(c) {
  const items = c.s.setup?.items, there = (k) => items?.find((i) => i.id === k)?.found, picked = c.ui.picked || { codex: there('codex') !== false, claude: there('codex') === false };
  const as = runAs(c), kinds = OFFER.map(([k]) => k).filter((k) => picked[k] && there(k) !== false);
  const go = async () => { const r = await c.s.ask('team', 'POST', '/v1/team', { kinds, windows: true, ...(as && { run_as: as }) }); if (r?.ok) c.s.refresh(); };
  const none = items && OFFER.every(([k]) => there(k) === false);
  return step('agent', 'Who may Claude Code message?', 'Claude Code can start it, and message the windows you have open. You approve each message.',
    h('div', { class: 'rows', key: 'who' }, OFFER.map(([k, name]) => row({ key: k, title: name, sub: there(k) === false ? 'Not installed on this computer' : as === 'me' && k === 'claude' ? 'It uses your own sign-in' : 'You sign in to it in the last step' }, toggle(c, { key: `pick-${k}`, label: name, on: Boolean(picked[k]) && there(k) !== false, off: there(k) === false, flip: (on) => c.set({ picked: { ...picked, [k]: on } }) }))),
      as && row({ key: 'as', cls: 'wrap', title: 'Run them as', sub: RUNS[as], room: RUNS.separate }, seg({ label: 'Run them as', value: as, options: [['me', 'You'], ['separate', `A ${SEPARATE}`]], pick: (x) => c.set({ runAs: x }) }))),
    h('div', { class: 'fin' }, btn('Ask my phone', go, { cls: 'y', disabled: c.offline || !kinds.length || c.s.busy.has('team') }), h('p', { class: 'sb' }, 'One fingerprint for all of it')), said(c, 'team'),
    none && note('none', '', 'Neither of them is on this computer. Install one of them first. ', h('a', { href: '#settings/tools' }, 'See your tools')));
}
const approve = (c, p) => step('approve', 'Approve it on your phone', 'It shows everything you just chose.', h('div', { class: 'fin' }, btn(c.ui.hand === true ? 'Change it' : 'Take it back', () => c.waits('team', p), { disabled: c.offline || c.s.busy.has('team') }), h('p', { class: 'wn' }, 'Waiting for your phone')));

// ---- as whom they run, if that is still open, and their sign-ins

function asMe(c) {
  const p = c.pending('reduced');
  return btn(p ? waitWords(c) : 'Run them as me', () => (p ? c.waits('reduced', p) : c.s.change('reduced', { op: 'reduced_protection', on: true })), { key: 'me', disabled: c.offline || isolating(c) || c.s.busy.has('reduced') });
}
function account(c) {
  const more = [isolating(c) && h('p', { class: 'wn', key: 'at' }, 'Working on it. This takes a few minutes, and then a window opens to sign in.'), said(c, 'reduced'), isolateProblem(c)];
  if (c.st.hub?.renew) return step('account', `Renew the ${SEPARATE}`, `ccu was updated, so your agents wait for this. ${WINDOWS ? 'Windows' : 'Your computer'} asks you once, and it takes a few minutes.`, h('div', { class: 'fin' }, isolateButton(c, 'Renew it')), more, h('p', { class: 'ab', key: 'undo' }, 'To run agents as you instead, first type this in a terminal: ccu isolate --undo'));
  if (c.ui.runAs === 'separate') return step('account', `Set up the ${SEPARATE}`, `${WINDOWS ? 'Windows' : 'Your computer'} asks you once. This takes a few minutes, and then a window opens to sign in.`, h('div', { class: 'fin' }, isolateButton(c), asMe(c)), more);
  return step('account', 'How should agents run?', 'Everything in ccu works either way, and you can change it later.',
    h('div', { class: 'rows', key: 'how' }, row({ key: 'me', title: 'As you', sub: RUNS.me }, asMe(c)), row({ key: 'separate', title: `As a ${SEPARATE}`, sub: RUNS.separate }, isolateButton(c))), more);
}
const signin = (c) => step('signin', 'Sign in to your agents', c.st.hub?.isolated ? 'They run as a separate user, so they need a sign-in of their own.' : 'It has a sign-in of its own, so your other Codex stays as it is.',
  h('div', { class: 'rows', key: 'who' }, toSignIn(c.st).map((a) => row({ key: a, title: agentName(c, a), sub: c.st.hub?.isolated ? 'A window opens for it' : 'Your browser opens for it' }, signInButton(c, a)))), c.st.hub?.isolated ? isolateProblem(c) : toSignIn(c.st).map((a) => signInProblem(c, a)));

function ready(c) {
  const may = targets(c.st).filter((t) => own(c.st.hub.agents, t)?.enabled && pairMode(c.st, 'claude-code', t) !== 'off'), of = (kind) => may.find((t) => c.st.hub.agents[t].kind === kind), who = of('codex') || of('claude') || may[0];
  return step('ready', 'ccu is ready', who ? `Open a new Claude Code window and type “ask ${toName(c.st, 'claude-code', who)} to say hello”.${pairMode(c.st, 'claude-code', who) === 'ask' ? ' Your phone asks you first.' : ''}` : `${sentence(c.st, 'claude-code', c.now)} You can change that on its page.`,
    h('div', { class: 'fin' }, h('a', { class: 'btn y', href: '#home' }, 'Open ccu')), h('div', { class: 'mark', key: 'mark' }, tick()));
}
