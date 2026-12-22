# Agent hub: design

Status: approved for implementation by the owner on 2026-12-21, subject to one
hole-finding review (results are recorded at the end). PRs target `main` and are
stacked on PR #2 (`security/approval-gate`).

## Goal

Grok, Claude Code, Codex (two accounts) and Forge plug into one hub on the
owner's computer. Any of them can start, text, watch and stop the others with no
window opening, only where the owner allowed it. The owner controls everything
from an Android app and from a Windows/Linux desktop app.

Non-goals: Cindro as the permission hub, ntfy/Google push, agents on the VM,
iPhone, starting Grok, Cursor in the first release.

Anti-goals: a public endpoint that reaches ccu's desktop tools directly; an
agent able to approve anything; a UI toggle that silently weakens security.

## Processes

| Process | Runs as | Listens on | Purpose |
|---|---|---|---|
| ccu core (exists) | owner | 127.0.0.1:8830 | Desktop tools, policy, approvals, audit, broker API for the hub |
| ccu device API (new listener in core) | owner | Tailscale IP:8834, TLS | Android app only |
| hub, local listener | agent account if isolated, else owner | 127.0.0.1:8833 | MCP for Claude Code, Codex, Forge |
| hub, public listener | same process as above | 127.0.0.1:8832 | The only Funnel target: MCP + OAuth |
| Desktop app | owner | none | Electron UI, talks to core on loopback with its own token |

The hub is a separate process because `ccu stop` kills its process tree, and so
that the internet-facing code is never in the process that holds desktop tools.

## Approvals (core)

- A paired phone holds a P-256 key in Android Keystore, usable only after a
  strong-biometric check per signature. Core stores the public key only.
- A request is a canonical JSON object: version, request id, nonce, kind, actor,
  target, project, full message, limits, created, expires. The phone signs
  `ccu-approval-v1\n` + decision + `\n` + sha256(canonical JSON).
- The phone computes the hash natively from the JSON it received, and the native
  biometric prompt shows actor, action and target. The web UI never supplies the
  bytes that get signed.
- Core verifies device, signature, decision, expiry and single use, atomically.
- Deny, stop and any tightening need no fingerprint. Approve and any loosening
  always do, from every UI. A desktop toggle to "on" creates a phone request.
- Requests over 8,000 characters are refused, never truncated.
- "Always allow" is removed. Texts from Grok always need approval.
- Timeouts: 10 minutes for agent actions, 60 seconds for screen actions.
- Policy changes that loosen anything are stored with the phone's signature.
- First pairing: `ccu pair-phone` shows a QR code with address, TLS certificate
  fingerprint and a single-use code valid for 5 minutes. Pairing a further phone
  needs a signature from a paired one, or an elevated prompt if it is lost.
  Pairing is refused while remote access or screen control is on.

## Funnel and Grok sign-in

- `ccu remote on --for <duration>`: phone approval, max 8 hours. Runs Funnel in
  the foreground as a child process so it dies with its parent. Startup, stop
  and expiry verify with `tailscale funnel status` that our port is closed.
- Public routes: `/mcp`, `/.well-known/oauth-*`, `/register`, `/token`,
  `/revoke`. Everything else is 404. The consent page is served only on the
  Tailscale device API and must be approved by phone signature.
- OAuth 2.1, authorization code + PKCE S256, exact redirect URI match, resource
  (audience) check. Registration only inside a 10-minute pairing window. Access
  token 10 minutes. Refresh tokens rotate; reuse revokes the whole grant.
- Tokens are stored as hashes. The public listener never accepts local tokens
  and never trusts forwarded headers for identity.
- Limits: 64 KiB bodies, header/body timeouts, global and per-token rates.
  Repeated failed authentication closes the Funnel and alerts the phone.
- Remote access refuses to start while the hub runs as the owner, unless the
  owner signs an explicit "allow without isolation" change.
- Whether Grok supports this flow is unverified. No static-token fallback on the
  public listener.

## Hub

Tools: `agent_profiles`, `agent_start`, `agent_send`, `agent_status`,
`agent_output`, `agent_diff`, `agent_stop`, `agent_list`. Callers see only their
own runs. Every start and send asks core's broker first; broker down means no.

- Pairs are directional and off by default. Depth is one: a hub-started run gets
  no hub access. Two runs at once in total. 30 minutes per run.
- Projects are named entries with a fixed path. Every run gets its own worktree
  on a `ccu/<run id>` branch. No push.
- No caller-supplied paths, flags, environment, or permission modes.
- Claude: the real `claude.exe`, `-p` with stream-json in and out,
  `--strict-mcp-config` with only a permission-prompt tool, so tool prompts
  become phone requests. `--max-budget-usd` set.
- Codex: one `codex app-server` per profile over stdio with its own
  `CODEX_HOME`; `on-request` approvals and `workspace-write` sandbox. Server
  approval requests become phone requests. Never `danger-full-access`.
- Forge: core pairs with Forge as a device and exposes only create, send, status
  and stop. Forge approvals stay in Forge. While a hub-started Forge run is
  active, starts from Forge are refused.
- Output is redacted for known secrets, paged, and marked as untrusted text.

## Screen control for Grok

Separate switch: fingerprint to start, 15 minutes maximum, bound to the one
OAuth grant. The hub forwards a short allowlist of screen tools to core, and core
checks the grant on every call. Look, click and type run without prompts;
launch, clipboard, Office writes and window close ask; `browser_eval` and
`browser_cdp` are blocked. A banner shows on screen. Ends on timer, emergency
stop or Funnel close.

## Apps

One web UI in `ui/` (static HTML/CSS/JS, no remote code, strict CSP, text nodes
only for agent text), bundled in both apps:

- **Android** (`android/`): Kotlin, Jetpack WebView (`androidx.webkit` asset
  loader, local assets only). Native code owns pairing, TLS pinning, the
  background connection, notifications, key storage and signing. No JS bridge
  method can sign; it can only ask native code to open the prompt for an id.
- **Desktop** (`desktop/`): Electron, which bundles Chromium, for Windows and
  Linux. Context isolation, sandbox on, no node integration, narrow IPC.

Screens: Approvals, Runs, Agents, Access (every switch), Log, Setup.
Every agent, account, pair, tool group, project, remote access and screen control
has an on/off switch and a plain list of what it can do.

Setup detects Claude Code, Codex, Forge, Tailscale and their versions and login
state, marks each as CLI or app, and offers install or sign-in. Installs run only
commands from a fixed built-in list, after the owner clicks.

## Isolation

`ccu isolate` prepares a non-admin `ccu-agents` account, a hub logon task and
shared project clones. It needs an elevated prompt, so the owner runs it. On
Linux it creates a system user and a systemd unit with sandboxing options.

## Phases

1. Core: signed approvals, device API, broker, switches, PR #2 gap fixes.
2. Hub: runs, worktrees, Claude and Codex adapters, local MCP.
3. Public listener: OAuth, Funnel controller, limits.
4. Web UI and desktop app, detection and installers (Windows and Linux).
5. Android app.
6. Screen control, Forge, isolation scripts, final install on Windows.

Each phase is test-first: a failing test is seen before the code. Each phase ends
with three subagent reviews (code and security, plan correctness, UI or
usability), fixes, and the full test suite.

## Cannot be proven by automated tests here

Grok's real sign-in, fingerprint and overnight pings on the owner's phone, the
isolated Windows account (needs elevation), and desktop packages on real Linux.
These are reported as untested until someone runs them.
