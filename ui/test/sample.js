// The state most tests start from, in the shape of docs/api.md.
export const base = () => ({
  me: 'desktop', locked: false, requests: [], phones: [],
  clients: { 'claude-code': { enabled: true, tiers: { read: 'allow', control: 'ask', dangerous: 'deny' }, tools: { type_text: 'deny' } } },
  tools: { type_text: 'control', screen_ocr: 'read', app_launch: 'dangerous' },
  connect: [{ name: 'codex', label: 'Codex', found: true, connected: false }, { name: 'forge', label: 'Forge', found: false, connected: false }],
  hub: {
    enabled: true, running: true,
    agents: { claude: { kind: 'claude', label: 'Claude Code', enabled: true, can: ['Edit files'] }, 'codex-1': { kind: 'codex', label: 'Codex (work)', enabled: false }, forge: { kind: 'forge', label: 'Forge', enabled: true } },
    projects: {}, pairs: { 'grok>claude': 'ask', 'claude-code>codex-1': 'allow' }, limits: { runs: 2, minutes: 30, messages: 20 },
    talk: { 'claude>codex-1': 'allow', '@grok>@codex': 'ask' },
    windows: { 'claude-code': { read: 'allow', change: 'allow', run: 'ask' }, codex: { read: 'allow', change: 'allow', run: 'allow' } },
  },
  windows: [{ id: 'win_a', app: 'claude-code', folder: 'music-app', busy: false, seen: 1, waiting: 1 }],
  hooks: [{ app: 'claude-code', label: 'Claude Code', found: true, file: '/home/you/.claude/settings.json', problem: null,
    ours: [{ id: 'check', events: ['PreToolUse'], installed: true, outdated: false, pending: false, last_ran: 5 }, { id: 'messages', events: ['Stop'], installed: false, outdated: false, pending: false, last_ran: null }], others: [] },
  { app: 'codex', label: 'Codex', found: true, file: '/home/you/.codex/hooks.json', problem: null,
    ours: [{ id: 'check', events: ['PreToolUse'], installed: true, outdated: true, pending: false, last_ran: null }, { id: 'messages', events: ['Stop'], installed: true, outdated: false, pending: false, last_ran: null }], others: [] }],
  runs: [], remote: { on: false }, screen: { on: false },
});
