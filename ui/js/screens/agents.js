import { h } from '../dom.js';
import { callers, modesFor, nameOf, pairMode, targets, tierMode } from '../view.js';
import { lever, signal, status, text, toggle, WORD } from '../parts.js';

const slot = (a, b) => `lever-${a}-${b}`;

export default function agents(c) {
  const from = callers(c.st), to = targets(c.st);
  if (!c.st.hub) return [h('h1', {}, 'Agents'), h('p', { class: 'lead' }, 'This version of ccu has no agent hub yet. Update ccu on your computer to use it.')];
  return [
    h('h1', {}, 'Agents'),
    !c.st.hub.enabled && h('div', { class: 'banner', key: 'huboff' }, h('div', {}, h('strong', {}, 'The agent hub is off'), h('p', {}, 'Agents can\'t start or text each other until you turn it on.')), h('a', { class: 'button', href: '#access' }, 'Go to the switch')),
    to.length > 0 && board(c, from, to),
    grok(c, to),
    to.map((id) => agent(c, id, from.filter((f) => f !== id))),
    !to.length && h('p', { class: 'lead' }, 'No agents are added yet. Install Claude Code or Codex in Setup.'),
  ];
}

function board(c, from, to) {
  const show = (a, b) => { const el = document.getElementById(slot(a, b)); el?.scrollIntoView({ block: 'center' }); el?.querySelector('[aria-pressed="true"]')?.focus(); };
  return h('div', { class: 'board', key: 'board' },
    h('table', {}, h('caption', {}, 'Who may start and text whom'),
      h('thead', {}, h('tr', {}, h('td', {}), to.map((b) => h('th', { scope: 'col', key: b }, nameOf(c.st, b))))),
      h('tbody', {}, from.map((a) => h('tr', { key: a }, h('th', { scope: 'row' }, nameOf(c.st, a)), to.map((b) => {
        const mode = pairMode(c.st, a, b);
        return h('td', { key: b }, a === b ? h('span', { class: 'self' }, h('span', { class: 'sr' }, 'Itself'))
          : h('button', { class: `cell${c.pending(`pair:${a}>${b}`) ? ' asked' : ''}`, 'aria-label': `${nameOf(c.st, a)} to ${nameOf(c.st, b)}: ${mode}`, on: { click: () => show(a, b) } }, signal(mode, 38)));
      }))))),
    h('ul', { class: 'legend' }, [['off', "Can't"], ['ask', 'You approve each time'], ['allow', 'Goes ahead without asking']].map(([m, w]) => h('li', { key: m }, signal(m, 26), h('b', {}, WORD[m]), h('span', {}, w)))));
}

function agent(c, id, from) {
  const a = c.st.hub.agents[id], key = `agent:${id}`, can = Array.isArray(a.can) ? a.can : [], name = nameOf(c.st, id);
  return h('section', { class: 'agent', key: id, 'aria-labelledby': `h-${id}` },
    h('header', {}, h('div', {}, h('h2', { id: `h-${id}` }, name), !a.enabled && h('p', {}, "Off, so nobody can start it")),
      toggle(c, { key, label: name, on: a.enabled, blocked: a.blocked, flip: (on) => c.s.change(key, { op: 'agent_set', name: id, enabled: on }) })),
    status(c, key), a.blocked && h('p', { class: 'why' }, text(a.blocked)),
    h('div', { class: 'can' }, h('h3', {}, 'What it can do'), can.length ? h('ul', {}, can.map((x, i) => h('li', { key: i }, text(x)))) : h('p', {}, a.enabled ? 'ccu has no list for this agent.' : 'Nothing while it is off.')),
    h('div', { class: 'may' }, h('h3', {}, 'Who may start and text it'), from.map((f) => {
      const k = `pair:${f}>${id}`;
      return h('div', { class: 'line', key: f }, h('span', {}, nameOf(c.st, f)),
        lever(c, { key: k, id: slot(f, id), label: `${nameOf(c.st, f)} to ${name}`, mode: pairMode(c.st, f, id), modes: modesFor(f), pick: (mode) => c.s.change(k, { op: 'pair_set', caller: f, target: id, mode }) }), status(c, k));
    })));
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
