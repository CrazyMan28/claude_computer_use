import { h } from '../dom.js';
import { picture } from '../picture.js';
import { pageOf } from '../rules.js';
import { ago, enc, toSeconds, whoName } from '../view.js';
import { dot, glyph, text } from '../parts.js';
import { steps } from './setup.js';

const FINGER = 'M5.4 15.4c1.1-1.600 1.500-3.300 1.500-5.250a3.080 3.080 0 0 1 6.200 0c0 .8 0 1.700-.2 2.500M10 10.200c0 2.700-.6 4.800-1.900 6.900M12.500 15.250c-.25.8-.6 1.600-1 2.250M3.900 12.900c.3-.9.4-1.750.4-2.750a5.670 5.670 0 0 1 9.750-3.900M15.500 8.750c.250 1.800.2 3.750-.25 5.670M3.300 6.400A7.750 7.750 0 0 1 10 2.700c1.900 0 3.700.7 5 1.800';
const LINE = { allow: [['Allow', 'goes ahead without asking'], h('path', { d: 'M0 6h38M38 2l7 4-7 4z', fill: 'currentColor' })], ask: [['Ask me', 'waits for your fingerprint'], h('path', { d: 'M0 6h38', 'stroke-dasharray': '7 5' }), h('path', { d: 'M38 2l7 4-7 4z', fill: 'currentColor' })], off: [['Off', 'stops at ccu'], h('path', { d: 'M0 6h30M31 0v12' })] };

export default function connections(c) {
  const p = picture(c.st, c.now, c.thin), { hot } = c.ui, phones = c.st.phones, some = p.to.length > 0;
  /** Pointing at a card or a line fades what has nothing to do with it. */
  const near = (x) => ({ mouseenter: () => c.set({ hot: x }), mouseleave: () => c.set({ hot: null }), focus: () => c.set({ hot: x }), blur: () => c.set({ hot: null }) });
  const cold = (l) => (hot && !((!hot.a || hot.a === l.a) && (!hot.b || hot.b === l.b)) ? ' cold' : '');
  const line = (key, cls, d) => h('svg', { key, class: `ln ${cls}`, viewBox: `0 0 100 ${p.height}`, preserveAspectRatio: 'none' }, h('path', { 'vector-effect': 'non-scaling-stroke', d }));
  const id = (l) => `${l.a}>${l.b || ''}`, look = (l) => `${l.mode}${l.dead ? ' dead' : ''}${cold(l)}`;
  const caption = (top, words, cls = '') => h('h2', { class: `cap ${cls}`, box: { top } }, words);
  return [
    h('div', { class: 'pic', box: { height: p.height } },
      h('div', { class: 'zone', box: { top: p.wall } }),
      h('div', { class: 'pc' }, caption(34, 'On the internet'), caption(p.wall + 9, 'On this computer'),
        p.from.map((f) => h('a', { key: f.id, class: `cd${f.id === 'grok' ? ' out' : ''}${f.live ? '' : ' no'}`, href: `#connections/${enc(f.id)}`, box: { top: f.y, height: f.h }, on: near({ a: f.id }) },
          h('b', {}, f.name), dot(f.dot, f.words), f.can.length > 0 && h('span', { class: 'do' }, f.can.map(([m, words]) => h('span', { class: `m nb ${m}`, key: words }, glyph(m), words, f.id !== 'grok' && h('span', { class: 'sr' }, `: ${m === 'off' ? 'off' : m === 'ask' ? 'asks you' : 'allowed'}`))))))),
      h('div', { class: 'pc', 'aria-hidden': 'true' }, p.lines.map((l) => [line(id(l), look(l), `M0 ${l.y}H100`), l.stop && h('i', { key: `e${id(l)}`, class: `end${cold(l)}`, box: { top: l.y } })])),
      h('div', { class: 'pc' }, h('p', { class: `gate${some ? '' : ' short'}` }, h('b', {}, 'ccu'), h('span', {}, p.gate)),
        p.lines.map((l) => h('a', { key: id(l), class: `gr m on ${l.mode}${cold(l)}${c.st.locked ? ' idle' : ''}`, href: `#permissions/${enc(l.to)}`, 'aria-label': l.label, title: l.label, box: { top: l.y - 15 }, on: near(l.b ? { a: l.a, b: l.b } : { a: l.a }) }, glyph(l.mode), l.words))),
      h('div', { class: 'pc', 'aria-hidden': 'true' }, line('phone', 'tel', 'M0 44H100'), h('span', { class: 'touch', box: { top: 44 } }, h('svg', { viewBox: '0 0 20 20' }, h('path', { d: FINGER }))),
        !c.st.locked && p.lines.filter((l) => l.b).map((l) => [line(id(l), look(l), `M0 ${l.y}C48 ${l.y} 52 ${l.y2} 98 ${l.y2}`), h('i', { key: `t${id(l)}`, class: `tip ${look(l)}`, box: { top: l.y2 } })])),
      h('div', { class: 'pc' },
        h('a', { class: `cd out${phones.length ? '' : ' no'}`, href: '#phones', box: { top: 8, height: 72 } }, h('b', {}, phones.length > 1 ? `${phones.length} phones` : phones.length ? text(phones[0].name) : 'Your phone'), dot(phones.length ? 'on' : 'off', phones.length > 1 ? 'Paired, approve' : phones.length ? 'Paired, approves' : 'Not paired yet')),
        caption(p.wall + 9, 'Can be messaged', 'rt'),
        p.to.map((t) => h('a', { key: t.id, class: `cd${t.live ? '' : ' no'}`, href: `#connections/${enc(pageOf(c.st, t.id))}`, box: { top: t.y, height: t.h }, on: near({ b: t.id }) }, h('b', {}, t.name), h('span', { class: 'sb' }, t.words))),
        !some && h('a', { key: 'none', class: 'cd no', href: '#setup', box: { top: p.wall + 38, height: p.card } }, h('b', {}, 'Nobody yet'), h('span', { class: 'sb' }, c.st.hub ? 'Add an agent in Setup' : "This version of ccu can't start agents")))),
    !some && c.st.hub && steps(c),
    some && h('ul', { class: 'lg', key: 'legend', 'aria-label': 'What the lines mean' }, Object.entries(LINE).map(([m, [[word, says], ...art]]) => h('li', { key: m }, h('svg', { class: `ln ${m}`, viewBox: '0 0 46 12', 'aria-hidden': 'true' }, art), h('span', {}, h('b', {}, word), ` ${says}`)))),
    windows(c),
  ];
}

/** The windows the owner opened, which can get messages while their hook is installed. */
function windows(c) {
  const list = c.st.windows;
  return list.length > 0 && h('section', { class: 'grp one', key: 'windows', 'aria-labelledby': 'h-windows' }, h('h2', { id: 'h-windows' }, 'Windows you have open'),
    list.map((w) => h('div', { class: 'row', key: w.id }, h('div', { class: 'tx' }, h('b', {}, `${whoName(c.st, w.app)} in `, text(w.folder)),
      h('span', { class: 'sb' }, [w.busy ? 'Working' : 'Ready for you to type', w.waiting > 0 && `${w.waiting} message${w.waiting > 1 ? 's' : ''} not shown yet`, toSeconds(w.seen) && `Last heard from ${ago(w.seen, c.now)}`].filter(Boolean).join('. '))),
    h('a', { class: 'btn sm', href: `#connections/${enc(w.app)}`, 'aria-label': `Open the page of ${whoName(c.st, w.app)}` }, 'Open its page'))));
}
