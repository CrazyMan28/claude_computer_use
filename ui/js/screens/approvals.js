import { h } from '../dom.js';
import { toolMode, tierMode } from '../rules.js';
import { hm, kindWords, own, preview, requestTitle, saysAll, shown, TIER, timeLeft, WORD, wrote } from '../view.js';
import { code, icon, text } from '../parts.js';

/** The phone's first page. Saying yes or no happens in the phone's own screen, which shows and signs the request. */
export default function approvals(c) {
  const list = c.waiting, open = list.find((r) => r.id === c.ui.open) || list[0];
  if (!list.length) return h('section', { class: 'calm' }, h('h2', { class: 'big' }, 'Nothing is waiting'), h('p', { class: 'lead' }, 'When something needs your OK, your phone pings and it shows up here.'));
  return h('div', { class: 'stack' }, list.map((r) => (r === open ? card(c, r) : h('button', { class: 'rq', key: r.id, 'aria-expanded': 'false', on: { click: () => c.set({ open: r.id }, `rq-${r.id}`) } },
    h('span', { class: 'tx' }, h('b', {}, requestTitle(c.st, r)), h('span', { class: 'sb' }, [kindWords(r), timeLeft(r.expires, c.now)].filter(Boolean).join(', '))), icon('down', true)))));
}

const typed = ['tool', 'window_tool', 'hook_on', 'hook_off']; // what these say is a command or a file, not a sentence

function facts(c, r, p) {
  const can = r.kind === 'agent_start' && own(c.st.hub?.agents || {}, r.target)?.can, tier = r.kind === 'tool' && own(c.st.tools, r.target), client = own(c.st.clients, r.actor), mode = tier && client && (toolMode(client, r.target) === 'default' ? tierMode(client, tier) : toolMode(client, r.target));
  return [p?.project && [r.kind === 'window_tool' ? 'Folder' : 'Project', text(p.project)], r.kind === 'tool' && ['Tool', code(r.target)], tier && own(TIER, tier) && ['Group', `${TIER[tier].name}${mode ? `, set to ${WORD[mode]}` : ''}`], Array.isArray(can) && can.length > 0 && ['It can', can.map((x, i) => h('p', { key: i }, text(x)))], p?.minutes && ['Time limit', hm(p.minutes * 60)]].filter(Boolean);
}

/** The message in a box of its own, with whose words it is above it. */
export const says = (c, r, said) => [h('p', { class: 'by', key: 'by' }, wrote(c.st, r)), h(typed.includes(r.kind) ? 'pre' : 'p', { class: 'box', key: 'box' }, text(said)),
  shown(said).some((p) => p.hidden) && h('p', { class: 'note', key: 'odd' }, 'This has hidden characters or long gaps. They are marked in yellow.')];

function card(c, r) {
  const p = preview(r), title = requestTitle(c.st, r), signIn = r.kind === 'grok_sign_in', said = !signIn && !saysAll(c.st, r) && p?.message, list = facts(c, r, p);
  return h('section', { class: 'ask0', key: r.id, 'aria-labelledby': `rq-${r.id}` },
    h('div', { class: 'kd' }, h('span', {}, kindWords(r)), h('span', { class: 'left' }, timeLeft(r.expires, c.now))),
    h('h2', { id: `rq-${r.id}`, tabindex: '-1' }, title),
    signIn && h('p', {}, "Type the code from Grok's own page. If you didn't start this yourself just now, deny it."),
    said && says(c, r, said),
    list.length > 0 && h('dl', {}, list.map(([k, v]) => [h('dt', { key: k }, k), h('dd', { key: `${k}-is` }, v)])),
    h('div', { class: 'acts' }, signIn && h('button', { class: 'btn y', key: 'code', on: { click: () => c.ccu.openSignIn() } }, 'Enter the code'),
      h('button', { class: `btn${signIn ? '' : ' y'}`, key: 'open', 'aria-label': `Review: ${title}`, on: { click: () => c.ccu.openApproval(r.id) } }, 'Review')));
}
