// How the app and ccu know each other. While ccu is away, any program can take its
// port, so nobody sends the token there: both sides sign what they say with it.
// The other half, and the reasons, are in src/claude_computer_use/proof.py.

import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

const digest = (raw) => createHash('sha256').update(raw).digest('hex');
const mac = (token, ...parts) => createHmac('sha256', token).update(parts.join('\n')).digest('hex');

export const PROOF = 'x-ccu-proof', NONCE = 'x-ccu-nonce', WHEN = 'x-ccu-time', BODY = 'x-ccu-body';

/** The proof for one request. `now` is in seconds. */
export const request = (token, method, path, nonce, when, body) => mac(token, 'ask', method, path, nonce, when, body);

/** The headers for one request. */
export function sign(token, method, path, raw = '') {
  const nonce = randomBytes(16).toString('hex'), when = String(Math.floor(Date.now() / 1000)), body = digest(raw);
  return { [NONCE]: nonce, [WHEN]: when, [BODY]: body, [PROOF]: request(token, method, path, nonce, when, body) };
}

/** The proof ccu gives with its answer to the request with this nonce. */
export const answer = (token, nonce, status, raw) => mac(token, 'answer', nonce, String(status), digest(raw));

export function same(a, b) {
  const [x, y] = [a, b].map((v) => Buffer.from(typeof v === 'string' ? v : ''));
  return x.length > 0 && x.length === y.length && timingSafeEqual(x, y);
}
