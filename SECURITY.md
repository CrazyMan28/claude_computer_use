# Security model

ccu can see your screen, type, click, launch programs and run JavaScript in
Chrome. Anyone who can call its tools can do anything you can do on this PC.
This file is how ccu decides who gets to do what.

## What was wrong before

- **One token for everything.** The token in `config.yaml` was shared by Claude
  Code, the Chrome extension and any other agent you gave it to. Whoever had it
  could call every tool, at any time, with no record.
- **No approvals.** Claude Code asks you before each tool call, but that prompt
  lives in Claude Code. An agent like a Grok bot connecting with the same token
  got no prompt at all.
- **No per-tool limits, no log, no off switch.**
- **The token also worked in the URL** (`?token=`), which ends up in logs and
  proxy histories, and DNS-rebinding protection was off.

## How it works now

Every call to `/mcp` is tied to a **client**, by its token:

| Client | Token | Where it can connect from | Default rules |
|---|---|---|---|
| `claude-code` | the one in `config.yaml` (set up by `ccu setup`) | this PC only, not through a proxy or Tailscale Funnel | allow (Claude Code prompts you itself) |
| anything you add, e.g. `grok` | its own, from `ccu client add grok` | this PC or your tailnet | **ask** for every call |

Each tool is in one **tier** (`src/claude_computer_use/security/tiers.py`):

- **read**: screenshots, OCR, window and tab lists, reading documents
- **control**: mouse, keyboard, clicking, switching windows and tabs
- **dangerous**: launching programs, `browser_eval`, `browser_cdp`, clipboard,
  writing Office files, closing windows. Any tool not listed is treated as
  dangerous.

For each call, the first matching rule wins:

1. kill switch on → **deny**
2. unknown, disabled or expired client → **deny**
3. a rule for this exact tool → allow / ask / deny
4. the rule for the tool's tier → allow / ask / deny
5. nothing matched → **deny**

**Ask** means the call waits until you approve or deny it on the approval page.
No answer within `approval_timeout_seconds` (default 60) is a deny. At most
`max_pending_per_client` (default 3) calls can wait at once, so an agent can't
flood you. Tools a client can never use are hidden from its tool list.

Every decision is written to `%LOCALAPPDATA%\ccu\audit.jsonl`: time, client,
tool, outcome and a short summary of the arguments (long values cut, anything
named like a password or token masked). Each line includes the hash of the line
before, so `ccu audit --verify` shows if the log was edited.

## Phone approvals

Anything that gives an agent more access, and every call whose rule is `ask`,
needs a signature from your paired phone. The desktop app and `ccu` can only ask.

1. `ccu pair-phone` shows a QR code. Scan it in the ccu app. The code works once,
   for five minutes, and also carries this computer's certificate fingerprint, so
   the app talks to this computer only.
2. The app makes two keys inside the phone. The **approval key** needs your
   fingerprint every time. The **session key** signs in, denies and stops.
3. Each request is built once as exact bytes. The phone signs a hash of those
   bytes and ccu checks it against the ones it kept. An approval works once, for
   that request only, and dies if any permission changes first.

Turning things off, denying, locking and stopping never need the phone.

A second phone needs the first one's signature. Lost your only phone? Run
`ccu reset-phones` as administrator: it removes every phone and leaves ccu locked.

**What this can't stop:** a program already running as you can edit ccu's own
files. Signatures protect you from remote callers and from agents that run under
a separate account.

## Network

- The main listener refuses to bind anything but `127.0.0.1` or a Tailscale address
  (100.64.0.0/10, fd7a:115c:a1e0::/48). The phone listener (8834, TLS) uses only a
  Tailscale address. `allow_public_bind: true` in
  `policy.yaml` overrides this; don't.
- Requests from outside loopback and Tailscale ranges are refused
  (`allowed_networks` in `policy.yaml`).
- DNS-rebinding protection is on for `/mcp`. If an agent reaches ccu by your
  Tailscale hostname, add it to `allowed_hosts` in `policy.yaml`, e.g.
  `["mypc.tailnet.ts.net:*"]`.
- Don't put ccu behind Tailscale Funnel, ngrok or any public tunnel. The
  `claude-code` token is refused through a proxy, but other clients are only as
  safe as their token.

## Commands

```powershell
ccu client add grok                     # new agent, ask-for-everything, 30-day token
ccu client add grok --preset watch      # screenshots allowed, everything else asks
ccu client set grok --tool browser_eval=deny --tier read=allow
ccu client rotate grok                  # new token, same rules
ccu client set grok --disable
ccu client remove grok
ccu client list
ccu lock / ccu unlock                   # emergency stop; unlocking needs your phone
ccu audit / ccu audit --verify
ccu setup --rotate-token                # new tokens for Claude Code, the extension and the desktop app
```

Presets: `ask` (default), `watch`, `readonly`, `trusted`, `deny`.

## Files

| File | What |
|---|---|
| `~/.ccu/config.yaml` | port, host, one token each for Claude Code, the extension and the desktop app |
| `~/.ccu/devices.json` | paired phones (public keys only) |
| `~/.ccu/tls/` | this computer's certificate and key for the phone listener |
| `~/.ccu/policy.yaml` | clients (token hashes only), rules, kill switch |
| `%LOCALAPPDATA%\ccu\audit.jsonl` | audit log |

## Moving an existing agent over

If you gave an agent the old `config.yaml` token, it keeps working only from
this PC directly. To cut it off completely and give it its own limited access:

```powershell
ccu setup --rotate-token      # Claude Code and the extension re-pair on their own
ccu client add grok           # give the agent this new token instead
```
