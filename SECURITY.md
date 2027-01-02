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

### ccu's own programs

The desktop app, the `ccu` command, the hooks, the program that runs the agents and the
one that faces the internet talk to ccu on this computer. They never send their token. Both sides sign what they say
with it, once, and what isn't signed isn't believed. So a program that takes ccu's
port while ccu is away learns nothing and can't say yes for you. When the program that
runs the agents hears a stranger there, it ends all of them at once, because one of
them may have put it there.

## Phone approvals

Anything that gives an agent more access, and every call whose rule is `ask`,
needs a signature from your paired phone. The desktop app and `ccu` can only ask.

1. `ccu pair-phone` opens the ccu app with a QR code. Scan it on the phone. It isn't shown in
   the terminal, where the agent that ran the command could read it. The code works once,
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
files. Signatures protect you from remote callers and from agents that run as a
separate user. If you let agents run as you, they are such a program.

## The hub

Agents started through the hub are held in four ways:

- **Who:** every caller and agent pair is off, ask or allow. Grok can only be off
  or ask. An agent that the hub started can't start, text or stop others, so chains
  can't grow. (Forge is the exception, see the limits below.) At most it can send
  messages, where you allow that (see below).
- **What:** agents get a copy of the project, never your folder. You see the
  changes and decide whether to apply them. Tests you listed for a project run
  without asking; the phone shows each one when you allow it.
- **How long:** a time limit for each run and a limit on runs at once. Requests
  that wait for your answer take no place, and each caller can have five of them. When ccu
  goes quiet, the runner stops everything by itself.
- **As whom:** you choose. With `ccu isolate` there are two accounts with few rights. `ccu-agents` runs
  agents, and can't open connections to your home network or tailnet. `ccu-hub`
  answers Grok, and can connect to nothing but this computer. Both run from a
  copy that only administrators can change, and each can read only its own token.

When an agent needs your OK and no phone is paired, the answer is no, at once.

**Without a separate user** everything works too, if you choose that agents run as
you. Your phone calls it "Reduced protection" and warns you in red, because it is:

- An agent, or a project it works on, can read and change your files and ccu's own
  keys. With those it could also give itself more rights. Use it only with agents
  and projects you trust.
- The server that Grok talks to runs as you as well. Somebody who finds a hole in it
  could reach your files. So ccu starts it only when you let Grok in, and ends it
  when the time is up or you shut Grok out. Your phone says so each time.
- Everything else stays: your fingerprint, the rules, the copies and the limits.

`ccu isolate` turns this off again, so an update can't quietly bring it back.

### Messages between agents

Who may write to whom is its own set of rules, each off, ask or allow, and all off
at first. Names in it are agents, your own Claude Code and Codex windows, and Grok.

- **Who can meet:** agents that ccu started reach only others that the same app
  started. Nobody can write to Grok, and Grok's messages always ask you. So do an
  agent's messages into one of your windows.
- **The key:** an agent that may write gets a key that only finds and messages
  agents. It works on this computer only and ends with the run. It isn't on a
  command line, but programs the agent runs can use it too.
- **What arrives** is marked as written by an agent, not by you, with a mark that
  the sender can't guess and so can't fake. ccu masks keys and passwords it
  recognises. An agent can still be talked into something by what it reads: rules,
  not good sense, are what hold it.
- **How much:** a run may send as many messages as you set (20 at first), and a
  window takes that many before you type in it again. Claude Code reports a prompt
  as typed also when a loop or a background agent wrote it, so a window never takes
  more than three times that number in an hour. Two agents can't keep each other
  going forever.
- **Where it comes from:** your phone and the window show which app started the
  agent that writes, for example Grok.
- The log has who wrote to whom, when and how much, but not what. When you end a
  rule, messages on their way are held back.

### Your own Claude Code and Codex windows

ccu can add **hooks**, small commands that these apps run at set moments. Nothing is
added until you approve the exact text with your fingerprint. ccu keeps a copy of the
settings file, adds its own lines and leaves the rest alone.

- **Incoming messages** shows messages from other agents, and wakes a Claude Code
  window that waits in a terminal. Everywhere else they show when a turn ends or you type.
  A Claude Code without a window (`claude -p`) gets none, and never waits for one. ccu is
  told that you typed, never what.
- **Permission check** asks ccu before each tool: read files, change files, and run
  commands and everything else are each allow, ask or deny. **Ask** goes to your
  phone. If ccu isn't running, only what is set to allow goes on. Loading a skill and
  starting another agent count as running something, because both can start programs
  that no check hears about. ccu's own tools on the screen count too, unless ccu asks
  you about them itself.

This guides an agent that plays fair. It is not a wall:

- A window runs as you, so a program in it could take the hooks out again.
- A project whose folder you trust can switch hooks off in its own settings. ccu says
  so only when your own settings do it.
- Codex runs hooks only after you trust them, with `/hooks` in a Codex terminal. For the
  ChatGPT app, `ccu codex-app` asks Codex itself to trust exactly ccu's hooks from your
  `hooks.json`, after your phone approved those commands, and only if Codex still shows
  them as they were when you approved. Codex saves it; ccu doesn't edit its settings for
  this. When one fails or
  takes too long, Codex may go on without it. It never asks about its web search, or
  about text for a command that already runs.
- Two windows of one app can't be told apart for certain, so one could write in the
  other's name.

## Grok and the internet

Remote access opens a Tailscale Funnel to one small program on
`127.0.0.1:8832`. Never point a Funnel, ngrok or another public tunnel at 8830
or 8834. ccu refuses to open its own while another one is on.

- **Off by default, never permanent.** Turning it on needs your signature and a
  time limit of at most 8 hours. It closes at the deadline, when the tunnel or
  server stops answering, on lock, and whenever you say so. ccu's clock decides,
  so a tunnel that is slow to close leads nowhere.
- **The program on the internet decides nothing.** It checks the sign-in and
  passes calls on. It can't approve, and holds one token that opens a handful of
  routes. Run by a separate user it can't read your files either. If you chose that
  agents run as you, it runs as you too, and only while Grok is let in.
- **Signing in** uses OAuth 2.1 with PKCE. Grok's page shows a code that you type
  on your phone. The phone shows which app asks, where it will be sent, and
  whether it was started from your own internet connection. That proves little: a
  link that somebody sent you and you opened at home looks the same. An app on
  your own computer, like Grok Bot, is sent to a `localhost` address. Any app
  there can use one, so it doesn't show who is asking, and the phone says so.
  New apps can connect only for ten minutes after you open this, and it closes
  after the first one.
- **One sign-in at a time.** Core names it and checks the name on every call. Access
  tokens last ten minutes, refresh tokens work once, and reusing an old one
  closes internet access. Disconnect and the emergency stop end it.
- **Strangers** meet limits per internet connection on registering, sign-in pages
  and slow uploads. When the program is full, whoever has been silent or slow the
  longest makes room, so a signed-in Grok keeps working. Someone with dozens of
  networks can still keep a *new* app from connecting while you have that open. A
  flood shows a warning in the app.

### Grok and your screen

A separate switch, at most 15 minutes, signed on your phone, for the sign-in that
exists at that moment. A red bar stays on the screen; its Stop button, the app or
the phone ends it. **Look** gives screenshots, the window list and finding text.
**Control** adds the mouse and ordinary keys. ccu checks the switch and the window
before every key and click, and before a drag is dropped. Grok can click and type
only in browsers, Office, Notepad, Paint, Acrobat, Spotify and VLC, and use only a
short list of shortcuts. Everything else is refused: terminals, code editors,
password managers, system settings, file dialogs and ccu itself.

This lowers the risk but can't remove it. With control, Grok can act as you in
any website where you are signed in, and a web page it reads can try to
talk it into something. Stay and watch.

## Known limits

- A program running as you can do what you can do, including to ccu.
- Claude Code, Codex and the browser extension send ccu a token, because that is how
  they connect. If another program takes ccu's port while ccu is away, they send it
  there. ccu can't start then, and `ccu setup --rotate-token` makes the old ones useless.
- Running a project's tests runs code an agent wrote, as `ccu-agents`. That code
  can reach that account's runner token and agent sign-ins.
- Agents can read files that every user of the computer can read, outside
  `C:\Users`.
- Forge works in your real folder, not a copy, and ccu can't stop an agent inside
  Forge from using Forge's own hub access.
- Tailscale runs the Funnel's servers. Your computer ends the encryption, but
  Tailscale controls your address's name and could in theory impersonate it.
- On Linux Grok can only look, because ccu can't tell which window is in front.
- The block on the home network covers what `ccu-agents` connects to itself.
  Windows opens shared folders and looks up names on behalf of programs, under its
  own account, so an agent may still reach a shared folder that asks for no
  password, or leak a little through name lookups.
- `ccu isolate` runs as administrator after you say yes to Windows. Say yes only when you, or
  the Claude you are talking to, just started it. Its window shows text from the
  agents' account when you sign in. ccu strips commands from it and hides links that don't
  lead to Claude's or OpenAI's own pages, but don't follow other instructions in it.
- After an update, separate accounts count again only once you rerun `ccu isolate`.
  Until then no agent starts. They never run as you instead, unless you remove the
  separate user with `ccu isolate --undo` and choose that.
- The separate accounts, Linux, a real Grok sign-in and a real phone have been
  tested with stand-ins only so far.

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
- Don't put port 8830 behind Tailscale Funnel, ngrok or any public tunnel. For
  Grok, use internet access (above), which opens a different port. The
  `claude-code` token is refused through a proxy, but other clients are only as
  safe as their token.

## Commands

```powershell
ccu connect --run-as me                 # agents and Grok's server run as you (your phone asks you)
ccu isolate                             # or as separate accounts, which can't open your files (Windows asks you)
ccu remote on --for 60 / ccu remote off # Grok's way in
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
| `~/.ccu/config.yaml` | port, host, one token each for Claude Code, the extension, the hooks and the desktop app |
| `~/.ccu/devices.json` | paired phones (public keys only) |
| `~/.ccu/tls/` | this computer's certificate and key for the phone listener |
| `~/.ccu/policy.yaml` | clients (token hashes only), rules, kill switch |
| `~/.ccu/remote.json` | the name of Grok's sign-in, not its tokens |
| `%LOCALAPPDATA%\ccu\public\grants.json` | hashes of Grok's tokens, if agents run as you |
| `C:\Program Files\ccu` (`/opt/ccu`) | with `ccu isolate`: the copy, and for each account its settings and folder |
| `%LOCALAPPDATA%\ccu\audit.jsonl` | audit log |
| `~/.claude/settings.json`, `~/.codex/hooks.json` | ccu's hooks, if you added them, beside a `.ccu-backup-` copy of the file as it was |

## Moving an existing agent over

If you gave an agent the old `config.yaml` token, it keeps working only from
this PC directly. To cut it off completely and give it its own limited access:

```powershell
ccu setup --rotate-token      # Claude Code and the extension re-pair on their own
ccu client add grok           # give the agent this new token instead
```
