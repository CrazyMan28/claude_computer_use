import { h } from '../dom.js';
import { hooksOff, hooksWords, hookView, TRUST } from '../rules.js';
import { ago, enc, own, visible } from '../view.js';
import { dialog, group, icon, status, text } from '../parts.js';
import { tooOld } from '../pieces.js';

const DOES = {
  check: (a) => `Before ${a} uses one of its own tools, it asks ccu: go ahead, ask you on the phone, or no.`,
  messages: (a) => `Shows messages from other agents in the ${a} you have open.`,
};

export default function hooks(c) {
  if (!c.st.hooks) return tooOld('old', 'hooks');
  return [
    h('div', { class: 'two cards', key: 'cards' }, c.st.hooks.map((x) => card(c, x))),
    group('nohooks', 'No hooks here', null, [['Grok bot', "Comes in over the internet and asks ccu directly, so there's nothing on this computer to hook into."], ['Forge', 'Asks ccu directly too, with the address and key you paste into Forge.']]
      .map(([name, words]) => h('div', { class: 'none', key: name }, h('b', {}, name), h('p', {}, words)))),
  ];
}

/** The app's own names for the moments. Nobody needs them to decide, so they are folded away. */
const events = (list, name) => list.length > 0 && h('details', { class: 'fold', key: 'ev' }, h('summary', { 'aria-label': `When ${visible(name)} runs` }, 'When it runs'), h('p', { class: 'ev' }, list.map((e, i) => h('span', { key: i }, text(e)))));

function card(c, app) {
  const name = visible(app.label || app.app), words = hooksWords(app), shut = Boolean(app.problem) && !hooksOff(app), good = !app.problem && app.ours.every((o) => o.installed && !o.outdated);
  return h('section', { class: 'hk', key: app.app, 'aria-labelledby': `h-${app.app}` },
    h('div', { class: 'hd' }, h('h2', { id: `h-${app.app}` }, text(app.label || app.app)), h('span', { class: `hs ${app.problem || app.ours.some((o) => o.outdated) ? 'bad' : good ? 'in' : ''}` }, app.found === false ? 'Not found here' : words)),
    h('p', { class: 'pt' }, h('code', {}, text(app.file))),
    app.problem && h('p', { class: 'note bad', key: 'problem' }, text(app.problem), shut && '. Until that is fixed, nothing in it can be changed here.'),
    app.ours.map((o) => hook(c, app, name, hookView(app, o.id), o.pending, shut)),
    app.others.length > 0 && [h('p', { class: 'oth', key: 'oth' }, 'From other tools. ccu shows these and never changes them.'),
      app.others.map((o, i) => h('div', { class: 'hr other', key: `o${i}` }, h('span', { class: 'hi other', 'aria-hidden': 'true' }, icon('other')), h('div', { class: 'tx' }, h('p', { class: 't0' }, h('b', {}, text(o.name))), events(o.events, o.name))))]);
}

/** What waits comes from the server, so this row keeps saying so after a reload too. */
function hook(c, app, name, v, pending, shut) {
  const key = `hook:${app.app}/${v.id}`, p = c.pending(key), waits = Boolean(p || pending), off = c.offline || waits || c.s.busy.has(key) || shut || (app.found === false && v.state === 'no');
  const there = v.act === 'Remove', click = () => (there ? c.s.ask(key, 'POST', '/v1/hooks', { app: app.app, hook: v.id, on: false }) : show(c, app.app, v, name));
  return h('div', { class: 'hr', key: v.id },
    h('span', { class: `hi ${waits ? 'wait' : v.state}`, 'aria-hidden': 'true' }, icon(waits ? 'wait' : v.state)),
    h('div', { class: 'tx' }, h('p', { class: 't0' }, h('b', {}, v.name), h('span', { class: `hs ${v.state}` }, v.words), waits && h('span', { class: 'hs wait', role: 'status' }, 'Waiting for your phone')),
      h('p', { class: 'sb' }, own(DOES, v.id)?.(name)),
      !['no', 'unknown'].includes(v.state) && h('p', { class: 'sb' }, v.ran ? `Last ran ${ago(v.ran, c.now)}` : "Hasn't run since ccu started"),
      v.trust && !waits && h('p', { class: 'note', key: 'trust' }, TRUST),
      !p && status(c, key), events(v.events, `${v.name} in ${name}`)),
    v.state === 'bad' && !waits && h('button', { class: 'btn sm', 'aria-label': `Remove ${v.name} from ${name}`, disabled: off, on: { click: () => c.s.ask(key, 'POST', '/v1/hooks', { app: app.app, hook: v.id, on: false }) } }, 'Remove'),
    p ? h('button', { class: 'btn sm', key: 'cancel', 'aria-label': `Cancel: ${v.name} in ${name}`, disabled: c.offline, on: { click: () => c.cancel(key, p.id) } }, 'Cancel')
      : h('button', { class: `btn sm${there ? '' : ' w'}`, key: 'act', id: `act-${key}`, 'aria-label': `${v.act} ${v.name} ${there ? 'from' : 'in'} ${name}`, disabled: off, on: { click } }, v.act));
}

/** Show the exact lines first. They come from the server, which is also what will write them. */
async function show(c, app, v, name) {
  c.set({ dialog: { kind: 'hook', app, v, name } });
  const r = await c.s.call('GET', `/v1/hooks/${enc(app)}/${enc(v.id)}`);
  if (c.ui.dialog?.v !== v) return;
  c.set({ dialog: { ...c.ui.dialog, ...(r.ok ? { file: r.body.file, entry: r.body.entry } : { problem: r.body.error || "Can't reach ccu." }) } });
}

export function hookDialog(c) {
  const { app, v, name, file, entry, problem } = c.ui.dialog, key = `hook:${app}/${v.id}`, close = () => c.set({ dialog: null }, `act-${key}`), repair = v.state === 'bad';
  return dialog({ id: 'hook', title: `${v.act} ${v.name} in ${name}?`, close },
    problem ? h('p', { class: 'note bad', role: 'alert' }, text(problem)) : !file ? h('p', { role: 'status' }, 'Reading the file') : [
      h('p', {}, repair ? "ccu's lines in this file are not what they should be now, so this hook may not work. ccu puts these in their place:" : `ccu adds this to ${name}'s own file:`),
      h('code', {}, text(file)), h('pre', { tabindex: '0', 'aria-label': 'What is added' }, text(entry)),
      h('p', {}, `The rest of the file stays as it is. Your phone asks for your fingerprint first.${app === 'codex' ? ' After that, type /hooks in Codex and trust it, or Codex won\'t run it.' : ''}`)],
    h('div', { class: 'acts' }, h('button', { class: 'btn', autofocus: true, on: { click: close } }, problem ? 'Close' : 'Cancel'),
      file && !problem && h('button', { class: 'btn w', disabled: c.offline, on: { click: () => { close(); c.s.ask(key, 'POST', '/v1/hooks', { app, hook: v.id, on: true }); } } }, v.act)));
}
