import { h } from '../dom.js';
import { callers, connection, level } from '../rules.js';
import { enc, whoName } from '../view.js';
import { dot, group, row, val } from '../parts.js';
import { hubRow } from './settings.js';

/** The phone's second page: everyone who connects, and what each is set to. */
export default function agents(c) {
  const s = c.st;
  return [h('div', { class: 'rows', key: 'all' }, callers(s).map((a) => {
    const at = connection(s, a, c.now), mode = level(s, a);
    return row({ key: a, id: `who-${a}`, lead: dot(at.dot), title: whoName(s, a), sub: at.words, href: `#agents/${enc(a)}` }, mode && val(mode, c.pending(`level:${a}`)));
  })), group('hub', 'All of them', null, hubRow(c))];
}
