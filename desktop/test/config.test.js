import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { configFile, readConfig } from '../src/config.js';

const dir = () => mkdtempSync(join(tmpdir(), 'ccu-test-'));
const TOKEN = 'T'.repeat(43);
const read = (text) => { const d = dir(); writeFileSync(join(d, 'config.yaml'), text); return readConfig({ CCU_HOME: d }, 'unused'); };

test('CCU_HOME wins, else ~/.ccu', () => {
  assert.equal(configFile({ CCU_HOME: join('x', 'y') }, 'home'), join('x', 'y', 'config.yaml'));
  assert.equal(configFile({}, 'home'), join('home', '.ccu', 'config.yaml'));
});
test('reads the port and the desktop token only', () => {
  assert.deepEqual(read(`bearer_token: other\nport: 8840\nhost: 0.0.0.0\ndesktop_token: ${TOKEN}\n`), { port: 8840, token: TOKEN });
});
test('port defaults to 8830', () => assert.equal(read(`desktop_token: ${TOKEN}\n`).port, 8830));
test('no file means not set up', () => {
  const d = dir(); mkdirSync(d, { recursive: true });
  assert.deepEqual(readConfig({ CCU_HOME: d }, 'unused'), { error: 'no_config' });
});
for (const [name, text] of [['broken yaml', '{{{: ['], ['a list', '- a'], ['no token', 'port: 8830'], ['a port that is not one', `port: 99999\ndesktop_token: ${TOKEN}`],
  ['a port in words', `port: "80@evil"\ndesktop_token: ${TOKEN}`], ['a token with a line break', 'desktop_token: "aaaaaaaaaaaaaaaaaaaaaaaa\\r\\nHost: x"']]) {
  test(`${name} is an unusable config`, () => assert.deepEqual(read(text), { error: 'bad_config' }));
}
