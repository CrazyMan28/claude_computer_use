import { h } from '../dom.js';
import { requestTitle, kindWords, timeLeft } from '../view.js';
import { icon, row } from '../parts.js';

/** The phone's first page. Pressing a request opens the phone's own screen, which shows, signs and denies it. */
export default function approvals(c) {
  if (!c.waiting.length) return h('section', { class: 'calm none' }, icon('approvals'), h('h2', { class: 'big0' }, 'Nothing is waiting'), h('p', { class: 'lead' }, 'Your phone pings when something needs your OK.'));
  return h('div', { class: 'rows asks' }, c.waiting.map((r) => row({ key: r.id, title: requestTitle(c.st, r), sub: [kindWords(r), timeLeft(r.expires, c.now)].filter(Boolean).join(', '), cls: c.ui.fresh.has(r.id) ? 'new' : '', on: () => c.ccu.openApproval(r.id) })));
}
