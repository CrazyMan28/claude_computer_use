import { h } from '../dom.js';
import { agentsOf, callers, connection as state, hookView, KINDS, TRUST } from '../rules.js';
import { ago, own, whoName } from '../view.js';
import { confirm, dot, group, icon, row, status } from '../parts.js';
import { agentRow, clientSwitch, connecting, connectStatus, finding, forgeKey, inbox, keyUntil, mayDo, mayMessage, pause, PAUSED, remote, screen, signOut, tooOld } from '../pieces.js';

const ABOUT = {
  grok: 'A separate app that you talk to. It comes in over the internet, only while you have opened access, and signs in with a code that you type on your phone.',
  'claude-code': 'On this computer only, with a key that ccu setup gave it.',
  codex: "On this computer only. ccu writes its address and a key into Codex's own settings.",
  forge: 'On this computer only, with the address and key you paste into Forge. It can be messaged without this.',
};

export default function connection(c) {
  const id = c.ui.id, app = c.st.connect.find((x) => x.name === id), client = own(c.st.clients, id), name = whoName(c.st, id), hub = c.st.hub;
  if (!callers(c.st).includes(id)) return h('p', { class: 'lead' }, 'This connection is no longer there.');
  const at = state(c.st, id, c.now), mine = hub ? agentsOf(c.st, id) : [], grok = id === 'grok';
  const ownKey = client && ` It also has a key that works from this computer${client.loopback_only ? '' : ' and your Tailscale network'}, also while internet access is closed.`;
  const where = own(ABOUT, id) ? `${ABOUT[id]}${(grok && ownKey) || ''}` : (client?.loopback_only ? 'On this computer only, with a key of its own.' : 'With a key of its own, from this computer or another one.');
  const button = grok ? c.st.remote?.connected && signOut(c) : app ? connecting(c, app) : client && pause(c, id);
  const may = !hub ? tooOld('may', 'messages between agents') : mayMessage(c, id, 'It may message', grok ? 'Always asks first, because it comes in from the internet.' : app && !app.connected ? 'These start to count once it is connected.' : null);
  const does = (!grok || client) && [mayDo(c, id, 'What it may do on this computer'), client && (app || id !== 'claude-code') && group('key', 'Its key', null, (app || grok) && clientSwitch(c, id), !app && row({ key: 'rm', title: 'Remove it', under: status(c, `rm:client:${id}`) },
    confirm(c, { key: `rm:client:${id}`, ask: 'Remove', label: `Remove ${name}`, lost: 'Its key stops working, and its rules are deleted.', run: () => c.s.change(`rm:client:${id}`, { op: 'client_remove', name: id }) })))];
  return [
    h('div', { class: 'ch', key: 'top' }, h('div', { class: 'tx' }, dot(at.dot, at.words), h('p', { class: 'lead' }, [where, keyUntil(c, client), !app && !grok && client?.enabled === false && PAUSED].filter(Boolean).join(' ')),
      grok ? status(c, 'signout') : app ? connectStatus(c, id) : status(c, `client:${id}`)), button),
    forgeKey(c, id),
    h('div', { class: 'two', key: 'cols' },
      h('div', { class: 'cl' }, grok ? [remote(c), screen(c), finding(c)] : [may, does, hooks(c, id)]),
      h('div', { class: 'cl' }, grok ? [may, group('inbox', 'Who may message it', 'Nobody. Grok bot sends messages and never gets any.'), does, hooks(c, id)] : [mine.map((b) => inbox(c, b)), own(KINDS, id === 'claude-code' ? 'claude' : id) && hub && messaged(c, id, mine)])),
  ];
}

const messaged = (c, id, mine) => group('messaged', "When it's messaged", !mine.length ? [`ccu can't start ${whoName(c.st, id)} yet, so nobody can message it. `, h('a', { href: '#setup' }, 'Add it in Setup')]
  : id === 'forge' ? 'Forge has to be open. It works in the real folder.' : 'ccu starts it in the background, on its own copy of one of your projects.', mine.map((b) => agentRow(c, b)));

function hooks(c, id) {
  const app = c.st.hooks?.find((x) => x.app === id);
  if (id === 'grok') return group('hooks', 'Hooks', 'None. Grok bot asks ccu directly, over the internet.');
  if (!['claude-code', 'codex'].includes(id)) return group('hooks', 'Hooks', `None. ${whoName(c.st, id)} asks ccu directly, with its own key.`);
  if (!app) return group('hooks', 'Hooks', null, tooOld('old', 'hooks'));
  return group('hooks', 'Hooks', null, app.ours.map((o) => {
    const v = hookView(app, o.id);
    return row({ key: v.id, title: v.name, sub: `${v.words}${v.ran ? `. Last ran ${ago(v.ran, c.now)}` : ''}.${v.trust ? ` ${TRUST}` : ''}`, lead: h('span', { class: `hi ${v.state}`, 'aria-hidden': 'true' }, icon(v.state)), under: status(c, `hook:${id}/${v.id}`) });
  }), row({ key: 'go', title: 'Install, repair or remove' }, h('a', { class: 'btn sm', href: '#hooks' }, 'Open Hooks')));
}
