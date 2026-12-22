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
| ccu core (exists) | owner | 127.0.0.1:8830 | Desktop tools, policy, approvals, audit, broker API |
| device API (supervised by core) | owner | Tailscale IP:8834, TLS | Android app only |
| hub | `ccu-hub` if isolated, else owner | 127.0.0.1:8833 local, 127.0.0.1:8832 public | MCP for local agents; the only Funnel target |
| agent runs | `ccu-agents` if isolated, else owner | none | Claude Code, Codex |
| desktop app | owner | none | Electron UI, own token to core on loopback |

Ports 8831-8834 are reserved: `choose_port` never picks them. 8830 starts first
and alone. The device listener is supervised with backoff, so a missing
Tailscale address can never take down Claude Code or Chrome.

Each role has its own token: Claude, extension, desktop, hub. The desktop token
may read, tighten and request, never loosen. The hub token reaches only a fixed
broker method list. Host and Origin are checked on every route, with no CORS.

## Approvals (core)

- Core builds each request once as exact UTF-8 bytes, stores them and sends them.
  The phone hashes the bytes it received and core verifies against its stored
  bytes. Nothing is re-serialised, so there is no canonical JSON.
- Signed input: `ccu-approval-v1\n` + decision + `\n` + SHA-256(bytes).
- The bytes include computer id, policy revision, request id, nonce, kind, actor,
  target, project, full message, limits, created and expires.
- The phone keeps two P-256 keys per computer. The approval key needs a strong
  biometric for each use. The session key signs login, deny and stop only, and
  core rejects it for approve or loosen.
- A native screen renders the full request from a strict parse (duplicate or
  unknown keys rejected, control and bidi characters made visible), and only that
  screen can sign. The web UI lists requests but can't sign or supply bytes.
- Resolving is one atomic step: check device, signature, decision, expiry, policy
  revision and single use, then re-run the full policy check.
- Stop, disable, lock, restart and any policy change void waiting requests.
- `agent_start` and `agent_send` return at once with an id and
  `awaiting_approval`, and take an idempotency key. Agent requests last 10
  minutes and screen requests 60 seconds. The run timer starts at launch.
- One signed start covers a stated scope: edits inside the run's own clone and the
  project's named test commands. Network, outside paths and other commands ask.
- Messages over 8,000 characters are refused, never cut.
- "Always allow" is gone. Texts from Grok always ask.
- Every loosening path, CLI included, goes through a signed request. The old 8831
  page loses all routes that approve, unlock or loosen.
- Pairing: `ccu pair-phone` shows a QR code with address, certificate fingerprint
  and a 5-minute single-use code. The first phone is trusted on first use. Later
  phones need a signature from a paired phone, or an elevated reset. Pairing is
  refused while remote access or screen control is on.

## Funnel and Grok sign-in

- `ccu remote on --for <duration>`: signed, 8 hours maximum. Core owns the Funnel
  child in a kill-on-close job object. Every public request also checks a
  wall-clock deadline, so sleep can't extend it. Never `tailscale funnel reset`:
  only our own port is closed, and that is verified.
- Public routes: `/mcp`, OAuth metadata, `/authorize`, `/register`, `/token`,
  `/revoke`. Everything else is 404.
- `/authorize` is a static page showing a short code. The owner types that code
  into the phone, which signs client id, redirect URI, resource and scopes. Only
  the browser session that holds the code gets redirected. A stranger's Grok shows
  a different code, so it can't be approved as the owner's.
- One pending authorization at a time. Registration is open only during a
  10-minute pairing window and closes after the first signed grant. Callback URLs
  are an exact allowlist.
- Public clients only (`none`) with PKCE S256. Metadata is overridden to say so.
  `validate_token_resource=True`, and the provider binds the resource itself.
  Codes and refresh tokens are consumed atomically and reuse revokes the grant.
  Access tokens last 10 minutes. Only token hashes are stored.
- Limits: 64 KiB bodies, timeouts, separate budgets for `/token`, `/register`,
  `/authorize` and `/mcp`. Junk is rejected cheaply and alerts at most once per
  period. It does not close the Funnel, because then anyone could switch it off.
  Refresh-token reuse does close it.
- Remote access is refused unless the hub is isolated.
- Whether Grok supports this is unverified. No static-token fallback in public.

## Hub

Tools: `agent_profiles`, `agent_start`, `agent_send`, `agent_status`,
`agent_output`, `agent_diff`, `agent_stop`, `agent_list`. Callers see only their
own runs. Core's broker decides; broker down means no.

- Pairs are directional and off by default. Depth is one: a hub-started run gets
  no hub access. Two runs at once. 30 minutes per run.
- Projects are named entries with a fixed path. Each run gets an independent clone
  (no shared objects, no remote, no credential helper), not a worktree. The owner
  imports results as a patch. Uncommitted owner changes are not included, and the
  UI says so.
- Hub git calls disable hooks and fsmonitor and use `--no-ext-diff --no-textconv`.
- No caller-supplied paths, flags, environment or permission modes. The child
  environment is built from an allowlist.
- Every run is in a kill-on-close job object (process group on Linux). The hub
  kills all runs if core's heartbeat stops.
- Claude: absolute `claude.exe`, never the PATH shim. `-p`, stream-json in and
  out, `--permission-mode manual`, `--setting-sources` without project,
  `disableAllHooks`, explicit `--tools`, `--strict-mcp-config`,
  permission-prompt tool. Tested against a hostile repo.
- Codex: absolute binary, one `app-server` per profile over stdio, own
  `CODEX_HOME` with a generated clean config and its own sign-in. Replies are only
  accept, decline or cancel; unknown requests are declined.
- Forge comes last, through its device pairing API (
  `src/main/remote/server.ts`), create, send, status and stop only.
- Output is redacted, paged by cursor and marked as untrusted text.

## Screen control for Grok

Off by default, signed, 15 minutes maximum, bound to one OAuth grant that core
issued. Two levels: look only (default), and look plus click and type.

Click and type is close to full control of the computer, and the approval screen
says so. Core checks the window before every input and allows only a short list
of programs: browsers, Office and a few ordinary ones. Everything else is refused.
This lowers the risk; it doesn't remove it. `browser_eval`, `browser_cdp` and
`app_launch` are blocked. A banner shows on screen.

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

## Emergency stop

In order: close the public listener, kill the Funnel, kill all runs, void
requests and grants, release held input, set the lock. It works from the phone,
the desktop app and `ccu lock`, without a fingerprint. Unlocking needs one.

## Upgrade and rollback

1. Back up `~/.ccu`, the extension folder and the installed version.
2. Stop the server, install, and split the shared token by role.
3. Re-register Claude Code; the extension re-pairs itself.
4. Check `/health` and one tool call. On failure, roll back automatically with the
   Funnel, hub and screen control off and the tokens rotated.

## Isolation

Two non-admin accounts: `ccu-hub` (internet-facing code and its secrets) and
`ccu-agents` (what the agents run as). Agents can't read the hub's secrets, and
neither can read or write core's code, policy or device registry. `ccu isolate`
sets this up and needs an elevated prompt, so the owner runs it. Each agent signs
in again under the new account. Linux uses two system users and systemd units.

**Trust boundary.** Phone signatures protect against remote callers and isolated
agents. They can't fully protect against a program already running as the owner,
which could edit ccu itself. So: remote access requires isolation; running agents
without it needs a signed "reduced protection" choice; core checks file
permissions on its own files at startup and turns hub features off if other
accounts can read or write them. Codex sandbox accounts currently have access
entries on ccu's folders, and setup removes those and rotates the tokens.

## Phases

0. Grok sign-in test server (needs the owner's Grok account to run).
1. Core: signed approvals, roles, broker, supervised listeners, PR #2 gaps, and a
   minimal Android approver so something can approve.
2. Hub: isolated clones, job objects, Claude adapter, then Codex.
3. Public listener: OAuth, Funnel control, limits.
4. Web UI, desktop app for Windows and Linux, detection and installers.
5. Full Android app.
6. Screen control, Forge, isolation scripts, upgrade and install on Windows.

Each phase is test-first: the failing test is seen before the code. Each phase
ends with three subagent reviews (code and security, plan correctness, UI and
usability), fixes, and the full suite.

## Cannot be proven by automated tests here

Grok's real sign-in, fingerprint and overnight pings on the owner's phone, the
isolated Windows account (needs elevation), and desktop packages on real Linux.
These are reported as untested until someone runs them.

## As built: where the code differs from the text above

Where the two disagree, this section is right.

**Processes**
- There is no local hub on 8833. Local agents use `/mcp` on 8830, which core serves.
- Agent runs belong to a separate **runner** process that pulls work from core.
  It has its own token, and stops every run when core goes quiet.
- The public process (127.0.0.1:8832) holds no permissions. It checks tokens and
  passes calls to core with the hub token, which opens `/hub/v1/*` only.
- With isolation on, the runner and public process run from an admin-owned copy in
  `C:\Program Files\ccu`. Each writes only inside its folder under `state`; its token
  is under `settings`, where it can only read. Nothing that runs as administrator
  touches what is inside `state`, because the account could have planted a link.
  Core checks the owner of the marker file `isolated.json` before trusting it.
- Projects reach the runner as a Git bundle, so it never reads the owner's folder.

**Grok sign-in**
- Several sign-ins can wait at once (100 in total, 10 per address). One at a time
  would let a stranger block the owner. An IPv6 /64 counts as one address.
- Core names the sign-in when the owner signs, and checks that name on every call.
  There is one at a time: a new one replaces the old. Disconnect and the emergency
  stop end it.
- The phone says whether the browser that started the sign-in uses the internet
  connection of this computer or of another of the owner's devices. Tailscale
  knows those addresses, so no outside service is asked.
- Registration closes again after the first signed sign-in.
- The first signed grant fixes the callback address. There is no built-in list,
  because Grok's address isn't documented.
- A refresh token used twice within 30 seconds is refused without an alarm, since
  a client may just retry. After that, reuse closes remote access.
- Ten wrong codes on the phone mean a five-minute wait.

**Agents**
- Claude Code asks permission through `--permission-prompt-tool stdio`.
- Limits: at most 6 runs at once and 120 minutes each. Defaults are 2 and 30. A run
  that says nothing for 10 minutes, or doesn't start within 2, is stopped.
- Each Codex run has its own app-server process.
- Callers are clients (`claude-code`, `codex`, `forge`, `grok`), agents are what they
  start (`claude`, `codex-1`, …). Connecting Codex or Forge as a caller makes a
  client that can use the hub tools and nothing else.
- Forge's bridge runs in core, because Forge's token must stay away from agents.
  Forge works in the owner's real folder, not a copy, and its approvals go to the
  phone.

**Screen control**
- Look: `desktop_screenshot`, `window_list`, `screen_find_text`. Control adds
  `mouse_move`, `mouse_click`, `mouse_drag`, `scroll`, `key_press`, `type_text` and
  `window_activate`. Nothing else is offered. No banner, no access.
- The switch and the window are checked again right before every key, click and
  wheel step, in the one place where ccu hands input to Windows. Letting go of a
  button or key is always allowed.
- Shortcuts are a short list of allowed ones, not a list of forbidden ones.
- It belongs to the sign-in that existed when the owner was asked. Linux: look only.

**Stopping**
- The emergency stop sets the lock first, then stops runs, then closes the tunnel
  and signs Grok out, and releases held keys and buttons. If the policy file can't
  be written, the lock still holds in memory.

**Known limits**
- Forge can't be kept from using the hub access that Forge itself has, so a run
  started in Forge could start others, within its pairs and limits.
- Running a project's tests runs code the agent wrote, as `ccu-agents`. That code
  can reach the account's runner token and agent sign-ins.
- Agents can read files that any normal Windows user can read, outside `C:\Users`.
  Codex can read whatever its account can.
- The setup scan can't tell whether a separate account's sign-in still works.

## Review record

One adversarial review on 2026-12-21 raised 20 findings (6 blockers). All were
accepted into this version except its advice to defer the Linux package, the
installers and the three reviews per phase, which the owner asked for.
