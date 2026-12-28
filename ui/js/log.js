// What happened, as one sentence and one more for how it ended. Entries come
// from the server's log, so everything in them is shown made safe.

import { Cap, HOOK, nameOf, own, PartyName, partyTo, toName, toolDoes, toSeconds, visible, whoName, whyWords, WORD, WINDOW_DOES } from './view.js';

const ENDS = {
  approved: 'You approved it.', denied: 'You denied it.', expired: 'Nobody answered in time.', voided: 'It was cancelled.',
  allowed: 'Your rule allows it.', awaiting_approval: 'Waiting for your phone.', done: "It didn't need your approval.", sent: 'It was sent.',
};
const REFUSED = ['denied', 'rejected', 'refused', 'expired', 'voided'];
const isRefused = (e) => REFUSED.includes(e.outcome);
const MARKS = { allow: ['approved', 'allowed', 'done', 'sent', 'on', 'extended'], off: [...REFUSED, 'off', 'turned off', 'signed out', 'disconnected', 'stopped'], ask: ['awaiting_approval'], bad: ['failed', 'warning', 'alarm'] };

const YOU = (id) => ['desktop', 'cli', 'phone'].includes(id) || String(id ?? '').startsWith('dev_');
const CHANGED = {
  pair_set: 'who may message whom', talk_set: 'who may message whom', client_rules: 'what an agent may use', client_add: 'who may connect', client_remove: 'who may connect',
  hub: 'messages between agents', agent_set: 'an agent', agent_remove: 'an agent', project_set: 'a project', project_remove: 'a project', limits: 'the limits',
  window_rules: 'what an app may do in your own windows', reduced_protection: 'whether agents run as you', any_folder: 'who picks the folder', unlock: 'the lock', lock: 'the lock',
};
const REMOTE = { on: 'Grok bot was let in from the internet', extended: 'Grok bot may stay longer', off: 'Grok bot was shut out', failed: 'Grok bot could not be let in', warning: 'Something odd came from the internet', alarm: 'Internet access was closed for safety', 'signed out': 'Grok bot was signed out' };
const RAN = { done: 'finished', failed: 'failed', stopped: 'was stopped', denied: 'did not start' };

/** Both sides of a rule that was changed, if the entry has them. */
function rule(s, a) {
  const mode = own(WORD, a.mode);
  if (!mode) return '';
  if (a.op === 'pair_set') return `${whoName(s, a.caller)} to ${toName(s, a.caller, a.target)} is ${mode}. `;
  return a.op === 'talk_set' ? `${PartyName(s, a.sender)} to ${partyTo(s, a.sender, a.receiver)} is ${mode}. ` : '';
}

/** `mark` is how it ended: allow, ask or off like a mode, or bad. */
export const logLine = (s, e) => ({ ...words(s, e), mark: Object.keys(MARKS).find((m) => MARKS[m].includes(e.outcome)) || null });

/** What an entry also holds. ccu doesn't log what messages say, and if one ever does, it isn't shown. */
export function details(e) {
  const { message, ...rest } = e.args || {};
  return Object.keys(rest).length ? rest : null;
}

function words(s, e) {
  const you = YOU(e.client), who = you ? 'You' : whoName(s, e.client), reason = visible(e.reason), args = e.args || {};
  const ok = ['approved', 'allowed', 'done', 'sent'].includes(e.outcome), end = own(ENDS, e.outcome) || [visible(e.outcome), reason].filter(Boolean).join(': ');
  const on = (name) => (e.outcome === 'allowed' ? (e.target ? name(e.target) : 'an agent') : name(e.reason)); // an ask that waited has its target as the reason
  const agent = (t) => nameOf(s, t), other = (t) => toName(s, e.client, t), asked = (what) => `${who} asked to ${what}`;
  switch (e.tool) {
    case 'agent_start': case 'agent_send': return { title: ok ? `${who} messaged ${on(other)}` : asked(`message ${on(other)}`), sub: end };
    case 'agent_message': {
      const from = PartyName(s, e.client), to = e.outcome === 'sent' ? partyTo(s, e.client, String(args.to ?? '').split(' ')[0] || 'an agent') : on((t) => partyTo(s, e.client, t));
      return { title: ok ? `${from} messaged ${to}` : `${from} asked to message ${to}`, sub: e.outcome === 'sent' && String(args.to).startsWith('@') ? 'Sent. The window shows it after its current turn.' : end };
    }
    case 'agent_ask': return { title: `${agent(e.client)} asked for your OK`, sub: end };
    case 'agent_run': return { title: `${e.target ? agent(e.target) : 'An agent'} ${own(RAN, e.outcome) || visible(e.outcome)}`, sub: `Started by ${who}. ${Cap(whyWords(reason))}`.trim() };
    case 'tool': return { title: asked(toolDoes(e.reason)), sub: end };
    case 'window_tool': return { title: `${PartyName(s, `@${e.client}`)} asked to ${own(WINDOW_DOES, e.reason) || `use ${reason}`}`, sub: end };
    case 'hook_on': case 'hook_off': {
      const [app, id] = String(e.reason ?? '').split('/');
      return { title: asked(`turn ${e.tool === 'hook_on' ? 'on' : 'off'} ${own(HOOK, id) || 'a hook'} in ${whoName(s, app)}`), sub: end };
    }
    case 'change': {
      const op = own(args, 'op') || e.reason, many = /^(\d+) changes$/.exec(op ?? ''), what = own(CHANGED, op) || (many ? `${many[1]} things` : 'a setting');
      return { title: ok ? `${who} changed ${what}` : asked(`change ${what}`), sub: `${rule(s, args)}${end}` };
    }
    case 'stop': return { title: `${who} stopped everything`, sub: reason };
    case 'remote':
      if (e.outcome === 'turned off') return { title: `${who} shut Grok bot out`, sub: '' };
      if (e.outcome === 'disconnected') return { title: `${who} signed Grok bot out`, sub: '' };
      return { title: own(REMOTE, e.outcome) || `Grok bot's way in: ${visible(e.outcome)}`, sub: reason };
    case 'remote_on': return { title: asked('let Grok bot in from the internet'), sub: end };
    case 'screen':
      if (e.outcome === 'on') return { title: 'Screen access opened', sub: e.reason === 'control' ? 'Grok bot could look, click and type.' : 'Grok bot could look.' };
      return e.outcome === 'off' ? { title: 'Screen access closed', sub: '' } : { title: 'Grok bot was stopped while it used the screen', sub: reason };
    case 'screen_on': return { title: asked('open screen access'), sub: end };
    case 'grok_sign_in': return { title: ok ? 'Grok bot signed in' : 'Someone on the internet asked to sign in as Grok bot', sub: end };
    case 'pair_phone': return { title: asked(`add a phone${reason && `, ${reason}`}`), sub: end };
    case 'remove_phone': return { title: asked(`remove a phone${reason && `, ${nameOf(s, e.reason)}`}`), sub: end };
    case 'pairing': return { title: e.outcome === 'opened' ? `${who} showed a pairing code` : 'A phone was paired', sub: reason };
    case 'resolve': return { title: 'An answer from a phone was refused', sub: reason };
    case 'reset_phones': return { title: `${who} removed every phone`, sub: reason };
    default: break;
  }
  if (e.tool === undefined) return { title: `${who} did something`, sub: end };
  return { title: asked(toolDoes(e.tool)), sub: toolEnd(e, reason) ?? end };
}

/** Tools have their own words for an outcome, and the reason says which rule it was. */
function toolEnd(e, reason) {
  if (e.outcome === 'approved') return ENDS.approved;
  if (e.outcome === 'rejected') return own(ENDS, e.reason) || `Not done: ${reason}`;
  if (e.outcome === 'denied') return `Your rules don't allow it${reason && ` (${reason})`}.`;
  return e.outcome === 'allowed' && /^screen: /.test(reason) ? 'Screen access was open.' : null;
}

/** ccu logs the answer to an ask as `tool` and then the tool itself. If its agent stopped waiting, there is only the first. */
const twice = (e, entries) => e.tool === 'tool' && entries.some((x) => x.client === e.client && x.tool === e.reason && Math.abs(toSeconds(x.ts) - toSeconds(e.ts)) < 3);

export function filterLog(s, entries, text, show) {
  const q = text.trim().toLowerCase();
  return entries.filter((e) => !twice(e, entries) && (show === 'all' || (show === 'denied') === isRefused(e))
    && (!q || Object.values(logLine(s, e)).concat(e.client, e.tool, e.reason, whoName(s, e.client)).some((v) => String(v ?? '').toLowerCase().includes(q))));
}
