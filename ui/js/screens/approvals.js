import { h } from '../dom.js';
import { preview, runCounts, requestTitle, timeLeft } from '../view.js';
import { signal, status, text } from '../parts.js';

export default function approvals(c) {
  const list = c.waiting, n = list.length;
  return [
    h('h1', {}, n ? `${n} request${n > 1 ? 's are' : ' is'} waiting` : 'Nothing is waiting'),
    !n && h('p', { class: 'lead' }, 'When an agent needs your OK, it shows up here and on your phone.'),
    !c.st.phones.length && h('div', { class: 'banner' }, h('div', {}, h('strong', {}, 'No phone is paired'), h('p', {}, 'Approving needs your fingerprint on a paired phone. Until then, agents can only do what is already allowed.')), h('a', { class: 'button', href: '#setup' }, 'Pair a phone')),
    n > 0 && h('ul', { class: 'requests' }, list.map((r) => h('li', { key: r.id }, c.phone ? onPhone(c, r) : onDesktop(c, r)))),
    c.s.notes.has('deny') && status(c, 'deny'),
    now(c),
  ];
}

const left = (c, r) => { const t = timeLeft(r.expires, c.now); return t && h('span', { class: 'left' }, t); };

function onPhone(c, r) {
  return [
    h('button', { class: 'request', on: { click: () => c.ccu.openApproval(r.id) } }, signal('ask', 34),
      h('span', {}, h('b', {}, requestTitle(c.st, r)), left(c, r)), h('span', { class: 'go' }, 'Read it')),
    r.kind === 'grok_sign_in' && h('button', { class: 'under', on: { click: () => c.ccu.openSignIn() } }, "Enter Grok's code"),
  ];
}

function onDesktop(c, r) {
  const p = preview(r);
  return h('article', { class: 'request' }, signal('ask', 34),
    h('div', {}, h('h2', {}, requestTitle(c.st, r)),
      h('p', { class: 'facts' }, left(c, r), p?.project && h('span', {}, 'Project ', text(p.project))),
      p?.message && h('div', { class: 'message', tabindex: '0', role: 'group', 'aria-label': 'Message preview' }, text(p.message))),
    h('div', { class: 'act' }, h('p', {}, 'Approve on your phone'),
      h('button', { 'aria-label': `Deny: ${requestTitle(c.st, r)}`, disabled: c.offline || c.s.busy.has('deny'), on: { click: () => c.s.ask('deny', 'POST', `/v1/requests/${encodeURIComponent(r.id)}/deny`) } }, 'Deny')));
}

function now(c) {
  const { hub, remote, screen, runs, locked } = c.st, working = runs.some((r) => ['starting', 'working'].includes(r.status));
  const rows = [
    ['access', 'Agent hub', hub?.enabled, !hub ? 'Not in this version' : locked ? 'Stopped' : hub.enabled ? (hub.running === false ? "On, but it isn't running" : 'On') : 'Off'],
    ['runs', 'Runs', working, runCounts(c.st)],
    ['access', 'Remote access', remote?.on, remote?.on ? `On, ${timeLeft(remote.until, c.now)}` : 'Off'],
    ['access', 'Screen control', screen?.on, screen?.on ? `${screen.level === 'control' ? 'Click and type' : 'Look only'}, ${timeLeft(screen.until, c.now)}` : 'Off'],
    hub?.reduced_protection && ['access', 'Reduced protection', true, 'On'],
  ].filter(Boolean);
  return h('section', { class: 'now', 'aria-labelledby': 'h-now' }, h('h2', { id: 'h-now' }, 'Right now'),
    h('ul', {}, rows.map(([to, name, on, words]) => h('li', { key: name }, h('a', { href: `#${to}` }, signal(on && !locked ? 'allow' : 'off', 28), h('b', {}, name), h('span', {}, words))))));
}
