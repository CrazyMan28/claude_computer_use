import { h } from '../dom.js';
import { callers, connection } from '../rules.js';
import { own, whoName } from '../view.js';
import { finding, hubRow, mayDo, mayMessage, remote, screen, tooOld } from '../pieces.js';

/** Whose modes the phone shows. */
export function whose(c) { const all = callers(c.st); return all.includes(c.ui.who) ? c.ui.who : all[0]; }

/** The phone's second page: every rule that can be off, ask or allow, one connection at a time. */
export default function modes(c) {
  const all = callers(c.st), who = whose(c), name = whoName(c.st, who), grok = who === 'grok';
  return [hubRow(c),
    h('div', { class: 'who', key: 'who', role: 'group', 'aria-label': 'Whose modes' }, all.map((a) => h('button', { key: a, 'aria-pressed': String(a === who), on: { click: () => c.set({ who: a }) } }, whoName(c.st, a)))),
    h('div', { class: 'cl', key: who }, grok && (c.st.remote?.connected ? [remote(c), screen(c), finding(c)] : [remote(c), finding(c), screen(c)]),
      c.st.hub ? mayMessage(c, who, `${name} may message`, grok ? 'It always has to ask.' : connection(c.st, who, c.now).live ? null : 'Not connected. These count once you connect it on your computer.') : tooOld('hub', 'messages between agents'),
      (!grok || own(c.st.clients, 'grok')) && mayDo(c, who, `${name} may do on your computer`))];
}
