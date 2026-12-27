import { h } from '../dom.js';
import { applyCommand, clock, diffLines, hm, isLive, nameOf, own, placeOf, runWord, timeLeft, toSeconds, visible, whoName, whySaid } from '../view.js';
import { btn, code, copyable, dot, group, note, quote, row, said, sheet, text } from '../parts.js';

export const runTitle = (c) => { const r = c.st?.runs.find((x) => x.id === c.ui.id); return r ? `${nameOf(c.st, r.target)} on ${visible(placeOf(r.project))}` : 'Not listed any more'; };

/** One piece of work: what the agent is doing, and what it changed. */
export default function run(c) {
  const r = c.st.runs.find((x) => x.id === c.ui.id);
  if (!r) return h('p', { class: 'lead' }, 'ccu keeps only the latest ones.');
  const o = c.s.output.get(r.id), key = `stop:${r.id}`, live = isLive(r), start = toSeconds(r.started), by = whoName(c.st, r.caller), end = toSeconds(r.ends), why = whySaid(r.why);
  const facts = [start === null ? `Asked for by ${by}` : `Asked for by ${by}, started ${clock(start, c.now)}`, live && end && `${timeLeft(end, c.now)}${start ? ` of ${hm(end - start)}` : ''}`, r.messages > 0 && `${r.messages} message${r.messages === 1 ? '' : 's'} with other agents`].filter(Boolean).join('. ');
  return h('div', { class: 'one cl' },
    h('div', { class: 'rows' }, row({ key: 'is', lead: dot(live ? 'on' : 'off'), title: runWord(c.st, r), sub: facts }, live && btn('Stop it', () => c.stopRun(r.id), { cls: 'r', disabled: c.offline || c.s.busy.has(key) })), !live && r.changes > 0 && changes(c, r)),
    placeOf(r.project) !== r.project && h('p', { class: 'sb', key: 'at' }, 'A copy of ', code(r.project)),
    why.words && h('p', { class: 'lead', key: 'why' }, text(why.words)), why.said && quote(why.said.by, why.said.text), live && r.last && quote('Last said', r.last),
    r.status === 'awaiting_approval' && h('p', { class: 'lead' }, 'It starts once you approve it on your phone.'), r.text === 'awaiting_approval' && h('p', { class: 'lead' }, `${by} wants to send it a message, which needs your OK.`),
    group('output', 'What it wrote', o?.cut && note('cut', '', 'Only the latest 2,000 lines are kept here.'),
      h('div', { class: 'output', role: 'log', 'aria-live': 'off', tabindex: '0', 'aria-label': 'What it wrote' },
        !o || (!o.items.length && o.reading) ? h('p', { class: 'note' }, 'Reading') : !o.items.length && !o.error && h('p', { class: 'note' }, live ? 'Nothing written yet' : 'It wrote nothing'),
        o?.items.map((i) => h('div', { class: `line ${i.kind === 'text' || !i.kind ? 'said' : 'did'}`, key: i.n }, i.kind && i.kind !== 'text' && h('b', {}, text(i.kind), ' '), text(i.text))),
        o?.error && h('p', { class: 'note bad' }, text(o.error)))));
}

/** Agents work on a copy, so this is how their work gets back into the project. */
function changes(c, r) {
  const key = `patch:${r.id}`, off = c.offline || c.s.busy.has(key);
  const see = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/read', { run: r.id }); if (a?.ok) c.open({ kind: 'diff', text: a.body.text, cut: a.body.cut }); };
  const save = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/save', { run: r.id, project: placeOf(r.project) }); if (a?.body.file) c.open({ kind: 'saved', file: a.body.file, project: r.project }); };
  return row({ key: 'changes', title: `${r.changes} file${r.changes === 1 ? '' : 's'} changed`, sub: 'In its own copy. Not in your folder yet' }, h('div', { class: 'acts' }, btn('See', see, { id: 'see', 'aria-label': 'See the changes', disabled: off }), btn('Save as a file', save, { id: 'save', cls: 'w', disabled: off })));
}
export function diffSheet(c, { text: patch, cut }) {
  const d = diffLines(patch);
  return sheet(c, { id: 'diff', title: 'What it changed', wide: true }, h('section', { class: 'diff', 'aria-label': 'Changes', tabindex: '0' }, d.lines.map((l, i) => h('div', { key: i, class: l.kind }, text(l.text || ' ')))),
    (cut || d.more) && note('more', '', 'This is only the first part. Save the changes to read all of them.'));
}
export const savedSheet = (c, { file, project }) => sheet(c, { id: 'saved', title: 'One more step', wide: true }, h('p', {}, 'The changes are in a file now. To put them in your project, open a terminal in ', code(own(c.st.hub?.projects, project)?.path || project), ' and run this:'), copyable(c, applyCommand(file), 'command'), said(c, 'saved'));
