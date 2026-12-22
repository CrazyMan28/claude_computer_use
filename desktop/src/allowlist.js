// The only calls the page may make, straight from docs/api.md. Approving,
// signing in and pairing as a phone are left out on purpose.

const ID = '[A-Za-z0-9_-]{1,80}';
const ROUTES = [
  ['GET', /^\/v1\/(state|setup)$/],
  ['GET', /^\/v1\/audit(\?limit=\d{1,3})?$/],
  ['GET', new RegExp(`^/v1/requests/${ID}$`)],
  ['GET', new RegExp(`^/v1/runs/${ID}/output(\\?after=[A-Za-z0-9_.~%-]{1,200})?$`)],
  ['POST', /^\/v1\/(change|stop|remote|remote\/pairing|remote\/disconnect|screen|pair\/start)$/],
  ['POST', new RegExp(`^/v1/(requests/${ID}/deny|runs/${ID}/stop|devices/${ID}/remove|setup/${ID})$`)],
];
const OPS = new Set(['lock', 'unlock', 'client_rules', 'client_remove', 'hub', 'agent_set', 'agent_remove',
  'project_set', 'project_remove', 'pair_set', 'limits', 'reduced_protection']);
const MAX_BODY = 64 * 1024;

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

export function allowed(method, path, body) {
  if (typeof method !== 'string' || typeof path !== 'string') return false;
  if (!ROUTES.some(([m, re]) => m === method && re.test(path))) return false;
  if (path === '/v1/change' && !(isObject(body) && OPS.has(body.op))) return false;
  if (body === undefined || body === null) return true;
  if (!isObject(body)) return false;
  try { return Buffer.byteLength(JSON.stringify(body)) <= MAX_BODY; } catch { return false; }
}
