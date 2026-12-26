import { h } from '../dom.js';
import { picture } from '../picture.js';
import { longestSentence, missing, sentence } from '../rules.js';
import { enc } from '../view.js';
import { btn, dot, icon } from '../parts.js';

/** Always there and always as high, so nothing moves when something starts to wait. */
function waiting(c) {
  const n = c.waiting.length;
  return h('section', { class: `wbar${n ? ' on' : ''}`, key: 'waits', 'aria-label': 'Waiting' }, icon('phone'), h('p', {}, n ? `${n} waiting on your phone` : 'Nothing is waiting for you'), n > 0 && btn('Show', () => c.open({ kind: 'waits' }), { id: 'show-waits', 'aria-label': 'Show what is waiting' }));
}

export default function home(c) {
  const s = c.st, p = picture(s, c.now), sel = p.from.some((n) => n.id === c.ui.sel) ? c.ui.sel : p.from.length > 1 ? p.from[1].id : p.from[0].id, far = (yes) => (yes ? '' : ' far');
  const to = p.lines.filter((l) => l.a === sel).map((l) => l.b), todo = missing(s);
  return [waiting(c),
    todo.length > 0 && h('section', { class: 'wbar todo', key: 'todo', 'aria-label': 'Setup' }, icon('settings'), h('p', {}, "Setup isn't finished"), h('a', { class: 'btn', href: '#setup' }, 'Continue')),
    h('div', { class: 'net', key: 'net' },
      h('div', { class: 'who', key: 'who' }, h('p', { class: 'say says', role: 'status', 'data-room': longestSentence(s, c.now) }, h('span', {}, sentence(s, sel, c.now))), h('a', { class: 'btn', href: `#agents/${enc(sel)}`, id: 'open-agent' }, 'Change what it may do')),
      h('div', { class: 'lg', key: 'lg' }, h('p', {}, 'From'), h('ul', { 'aria-label': 'What the lines mean' }, h('li', { class: 'ask' }, h('i', { 'aria-hidden': 'true' }), 'Asks you first'), h('li', { class: 'allow' }, h('i', { 'aria-hidden': 'true' }), 'Goes ahead')), h('p', {}, 'To')),
      h('div', { class: 'netw', box: { height: p.height } },
        h('ul', { class: 'side0', 'aria-label': 'Who connects' }, p.from.map((n) => h('li', { key: n.id }, h('button', { class: `node${n.id === sel ? ' me' : ''}`, box: { top: n.y }, 'aria-pressed': String(n.id === sel), on: { click: () => c.set({ sel: n.id }) } }, dot(n.dot), h('span', { class: 'tx' }, h('b', {}, n.name), h('span', { class: 'sb' }, n.words)))))),
        h('svg', { class: 'lines', viewBox: `0 0 100 ${p.height}`, preserveAspectRatio: 'none', 'aria-hidden': 'true' }, p.lines.map((l) => h('path', { key: `${l.a}>${l.b}`, class: `${l.mode}${l.dead ? ' dead' : ''}${far(l.a === sel)}`, 'vector-effect': 'non-scaling-stroke', d: `M0 ${l.y}C50 ${l.y} 50 ${l.y2} 100 ${l.y2}` }))),
        h('ul', { class: 'side1', 'aria-label': 'Who can be messaged' }, p.to.map((n) => h('li', { key: n.id }, h('div', { class: `node${far(to.includes(n.id))}`, box: { top: n.y } }, h('span', { class: 'tx' }, h('b', {}, n.name), h('span', { class: 'sb' }, n.words))))),
          !p.to.length && h('li', { key: 'none' }, h('div', { class: 'node far', box: { top: p.from[0].y } }, h('span', { class: 'tx' }, h('b', {}, 'Nobody yet')))))),
    )];
}
