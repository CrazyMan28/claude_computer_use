// The only calls the page may make, straight from docs/api.md. Approving,
// signing in and pairing as a phone are left out on purpose.

const ID = '[A-Za-z0-9_-]{1,80}';
const ROUTES = [
  ['GET', /^\/v1\/(state|setup)$/],
  ['GET', /^\/v1\/audit(\?limit=\d{1,3})?$/],
  ['GET', new RegExp(`^/v1/requests/${ID}$`)],
  ['GET', new RegExp(`^/v1/runs/${ID}/output(\\?after=[A-Za-z0-9_.~%-]{1,200})?$`)],
  ['POST', /^\/v1\/(change|stop|remote|remote\/pairing|remote\/disconnect|screen|pair\/start|team)$/],
  ['POST', new RegExp(`^/v1/(requests/${ID}/deny|runs/${ID}/stop|devices/${ID}/remove)$`)],
  ['POST', new RegExp(`^/v1/setup/${ID}((:|%3A)${ID})?$`)], // signin_codex:codex-1
  ['POST', /^\/v1\/(connect|hooks)$/],
  ['GET', /^\/v1\/hooks\/(claude-code|codex|cursor)\/(check|messages)$/],
];
const OPS = new Set(['lock', 'unlock', 'client_rules', 'client_remove', 'hub', 'agent_set', 'agent_remove',
  'project_set', 'project_remove', 'pair_set', 'talk_set', 'window_rules', 'limits', 'reduced_protection', 'any_folder']);
const MAX_BODY = 64 * 1024, MAX_CHANGES = 20;

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const isChange = (v) => isObject(v) && OPS.has(v.op) && !('changes' in v);
const isChanges = (v) => isObject(v) && Object.keys(v).length === 1 && Array.isArray(v.changes)
  && v.changes.length > 0 && v.changes.length <= MAX_CHANGES && v.changes.every(isChange);
const isConnect = (v) => isObject(v) && ['codex', 'cursor', 'forge'].includes(v.name) && Object.keys(v).every((k) => k === 'name' || (k === 'on' && typeof v.on === 'boolean'));
const isTeam = (v) => isObject(v) && Object.keys(v).length === ('run_as' in v ? 3 : 2) && (!('run_as' in v) || ['me', 'separate'].includes(v.run_as)) && Array.isArray(v.kinds) && v.kinds.length > 0 && v.kinds.length <= 2 && v.kinds.every((k) => ['claude', 'codex'].includes(k))
  && typeof v.windows === 'boolean';
const isHook = (v) => isObject(v) && Object.keys(v).length === 3 && ['claude-code', 'codex', 'cursor'].includes(v.app) && ['check', 'messages'].includes(v.hook) && typeof v.on === 'boolean';

export function allowed(method, path, body) {
  if (typeof method !== 'string' || typeof path !== 'string') return false;
  if (!ROUTES.some(([m, re]) => m === method && re.test(path))) return false;
  if (path === '/v1/change' && !isChange(body) && !isChanges(body)) return false;
  if (path === '/v1/connect' && !isConnect(body)) return false;
  if (path === '/v1/hooks' && !isHook(body)) return false;
  if (path === '/v1/team' && !isTeam(body)) return false;
  if (body === undefined || body === null) return true;
  if (!isObject(body)) return false;
  try { return Buffer.byteLength(JSON.stringify(body)) <= MAX_BODY; } catch { return false; }
}
