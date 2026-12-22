// ccu's side of proof.js, for the servers in the tests.
import { createHash } from 'node:crypto';
import { BODY, NONCE, PROOF, WHEN, answer, request, same } from '../src/proof.js';

/** Whether a request really comes from someone with this token. */
export const signed = (token, q, body) => same(q.headers[PROOF], request(token, q.method, q.url, q.headers[NONCE], q.headers[WHEN], q.headers[BODY]))
  && q.headers[BODY] === createHash('sha256').update(body).digest('hex') && Math.abs(Date.now() / 1000 - q.headers[WHEN]) < 60;

/** Answers the way ccu does. */
export const say = (token, r, raw = '', status = 200, headers = {}) => { r.writeHead(status, { ...headers, [PROOF]: answer(token, r.req.headers[NONCE], status, raw) }); r.end(raw); };
