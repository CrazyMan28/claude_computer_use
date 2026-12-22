// Port and desktop token from ccu's own config. Read again on every
// connection, so a changed port or token is picked up without a restart.

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parse } from 'yaml';

export const configFile = (env, home) => join(env.CCU_HOME || join(home, '.ccu'), 'config.yaml');

export function readConfig(env, home) {
  let text;
  try { text = readFileSync(configFile(env, home), 'utf8'); } catch (e) { return { error: e.code === 'ENOENT' ? 'no_config' : 'bad_config' }; }
  try {
    const { port = 8830, desktop_token: token } = parse(text) ?? {};
    if (!Number.isInteger(port) || port < 1 || port > 65535) return { error: 'bad_config' };
    if (typeof token !== 'string' || !/^[A-Za-z0-9_-]{20,200}$/.test(token)) return { error: 'bad_config' };
    return { port, token };
  } catch { return { error: 'bad_config' }; }
}
