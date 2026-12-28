# ccu app API (v1)

One JSON API, two doors:

- **Desktop:** `http://127.0.0.1:<port>` (port and `desktop_token` in `~/.ccu/config.yaml`).
  Every request and every answer is signed with that token, and nobody sends it: see
  "Signing" below. Never send an `Origin` header: call it from the Electron main
  process, not a page. Can read, tighten, deny and *ask*.
- **Phone:** `https://<tailscale ip>:8834`, self-signed certificate pinned by the
  SHA-256 of its DER bytes. Can also approve, with a signature.

Errors are `{"error": "plain words"}` with a 4xx status. Two come from the web framework and say
`{"detail": ...}` instead: 404 for an unknown path and 422 for a query parameter of the wrong type.
The phone door takes bodies up to 64 KiB.

Both doors refuse a `Host` that isn't theirs (421) and any `Origin` (403). The desktop door's names are
`127.0.0.1:<port>`, `localhost:<port>` and whatever the owner allowed; the phone door takes only an IP address.

## Signing (desktop)

While ccu is away, any program can take its port. So the app and the `ccu` command prove that they have
the token without sending it, and believe only answers that prove the same. `mac` is HMAC-SHA256 with the
token as its key, over the parts joined by `\n`, in hex.

| Header | In a request |
|---|---|
| `x-ccu-nonce` | 32 random hex digits, good for one request |
| `x-ccu-time` | seconds since 1970, at most 60 away from ccu's clock |
| `x-ccu-body` | SHA-256 of the body in hex, also for an empty one |
| `x-ccu-proof` | `mac("ask", method, path with its query, nonce, time, body hash)` |

The answer carries `x-ccu-proof: mac("answer", nonce, status, SHA-256 of the body)`. `GET /v1/events` never
ends, so its answer is signed as if it were empty; the events that follow arrive on that same connection.
A 401 isn't signed.

Send `POST /v1/hello` first and the real request on the same connection, never on a new one. Then a
stranger doesn't get to see the request either. The hooks, the runner and the internet process use the
same signing at `/hook/`, `/runner/` and `/hub/`, each with its own token. The code is in
`src/claude_computer_use/proof.py` and `desktop/src/proof.js`.

## Pairing (phone)

QR: `ccu://pair?h=<ip>&p=<port>&f=<cert sha256 hex>&c=<code>&i=<computer id>`

`POST /v1/pair {code, name, approval_key, session_key}`; keys are base64 DER SPKI, P-256,
different from each other.
- 200 `{device, computer}` first phone.
- 202 `{request, poll, computer, mark}` later phones: wait for the first phone to approve,
  polling `POST /v1/pair/status {poll}` -> `{status, device}`. Show `mark`.
- 403 code wrong, used or older than 5 minutes.

`POST /v1/login/challenge {device}` -> `{challenge, computer}`, then
`POST /v1/login {device, challenge, signature}` -> `{token, expires}` (1 hour). The session key
signs the UTF-8 bytes `ccu-login-v1\n<computer>\n<device>\n<challenge>`. All signatures are
base64 of DER ECDSA with SHA-256. Check that `computer` equals the paired one.

## Shared routes

| Route | Notes |
|---|---|
| `GET /v1/state` | Everything the UI shows, below |
| `GET /v1/events` | Server-sent events: `ready`, `changed` (fetch state again), comments as heartbeat every 25 s |
| `GET /v1/audit?limit=` | `{entries: [{ts, client, tool, outcome, reason, args, target?, run?, request?}]}` newest first. `target` is the agent or tool it was about, `run` the run, `request` what the phone was asked. A sent message has `args: {to, length}`, never its text |
| `POST /v1/change <op>` | `{status:"done"}` or `{status:"awaiting_approval", id}` |
| `POST /v1/change {changes: [<op>, ...]}` | 1 to 40 operations (ccu's own pages send at most 20), all or nothing, with one approval that lists everything they allow |
| `GET /v1/requests/{id}` | `{status: awaiting_approval, approved, denied, voided or expired}`, and `why` if it was approved but could not be done |
| `POST /v1/stop` | Emergency stop. No fingerprint |
| `GET /v1/runs/{id}/output?after=<cursor>` | `{items:[{n, kind, text}], next, done}`. Untrusted text |
| `POST /v1/runs/{id}/stop` | `{status:"done"}` |
| `POST /v1/remote {on, minutes}` | Public access for Grok. On needs approval, max 480 minutes |
| `POST /v1/remote/pairing` | Lets a new Grok sign-in start for 10 minutes. Only while Grok bot is let in |
| `POST /v1/remote/disconnect` | Signs Grok out everywhere. No approval needed |
| `POST /v1/screen {on, level, minutes}` | `level` is `look` or `control`. On needs approval, max 15 minutes |

Desktop only: `GET /v1/runs/{id}/patch`, the run's changes as `text/plain`, byte for byte, to apply with
`git apply` (untrusted; 400 says why if there is no patch); `POST /v1/connect {name: codex, cursor or forge, on?: true or false}`,
below; `POST /v1/requests/{id}/deny`; `POST /v1/pair/start` -> `{code, expires, computer,
host (null if Tailscale is off), port, fingerprint}`; `POST /v1/devices/{id}/remove`;
`POST /v1/folder {path}` -> `{path, name, problem}`: what a folder would be called as a project, and why agents couldn't
work in it, or null; `POST /v1/team {kinds: [codex, claude, cursor, grok], folder?, rule?: ask or allow, windows?, check?}`: everything
the owner chose for these agents, as one `change`, below;
`GET /v1/setup` -> `{open, items:[{id, name, type: cli or app, found, version, signed_in (true, false or null),
detail, actions:[{id, label, command}]}]}`; `POST /v1/setup/setup_claude` opens the owner's Claude Code in a window,
with ccu's skill started, and `open` is true until that window is closed; `POST /v1/setup/{action id}` -> `{status:"started"}`,
progress shows up in the next `GET /v1/setup` as `busy` and `last_result`;
`POST /v1/hooks {app, hook, on}` and `GET /v1/hooks/{app}/{hook}`, below.

Phone only: `POST /v1/requests/{id}/resolve {decision: approve or deny, signature}`.
Signature input: `ccu-approval-v1\n` + decision + `\n` + the 32 raw bytes of SHA-256(raw).
Approve uses the approval key, deny the session key.

### Everything at once

`POST /v1/team` is what `ccu connect` and the first steps in the app use. In one approval it turns the hub on, lets
Claude Code start and message a Codex or another Claude Code, and gives Codex and Cursor their entry for ccu. They may work
in any Git project (`any_folder`), or only in `folder` if there is one. `grok` may message all of them too, and always asks. With `windows` messages also reach the windows the owner has open, and with `check`
those windows ask before they change files or run commands: for both ccu adds its hooks. `run_as` is `me` or `separate`:
whether agents run as the owner. Only `ccu isolate` makes the separate user. `rule` is how messages go.
Without it a rule that exists stays, and a new one asks. The phone shows each rule, also one that gets
stricter, and each file ccu will edit. If one of the files can't be edited, or the rules can't be saved, every file is
put back and no rule changes. A folder on another computer (`\\server\share`) is refused before anything looks for it. If there is nothing left to do the
answer is `{status:"done", nothing: true}`. A second call replaces a request that still waits.

### Connecting Codex, Cursor and Forge

`POST /v1/connect {"name": "codex"}` asks for a token that works on this computer only and may use no desktop or
browser tool, and answers `{status:"awaiting_approval", id}`. Once approved, ccu writes `[mcp_servers.ccu]` in Codex's
`config.toml` (`CODEX_HOME` is honoured) and changes nothing else in it. For `cursor` it writes `mcpServers.ccu` in
`~/.cursor/mcp.json` in the same way. If that can't be done safely the answer is a
400, or the approval is refused, and nothing changes. For `forge` the answer also has `url` and `token`, once, for the
owner to paste; the token works after the approval. Connecting again starts from no permissions. Asking again withdraws the earlier request. `"on": false` ends it at
once: `{status:"done"}`.

### Hooks

Hooks are small commands that Claude Code and Codex run at set moments, in the windows the owner opens. `app` is
`claude-code` or `codex`. `hook` is `check` (Permission check, `PreToolUse`) or `messages` (Incoming messages,
`SessionStart`, `UserPromptSubmit`, `Stop`).

`GET /v1/hooks/{app}/{hook}` -> `{file, entry}`: the file and the exact text ccu would add, to show first.
`POST /v1/hooks {"app", "hook", "on": true}` -> `{status:"awaiting_approval", id}`: always the phone. Once approved, ccu
backs the file up, adds its own entry and changes nothing else. If that can't be done safely the answer is a 400, or
the approval is refused, and nothing changes. `"on": false` -> `{status:"done"}`, except that removing `check` waits for
the phone while any of that app's `windows` rules is `ask` or `deny`, because it would end that rule.
Asking again withdraws the earlier request.

### Messages between agents

`hub.pairs` is about starting an agent and texting it. `hub.talk` is about everything else: `"<sender>><receiver>"` with
`off`, `ask` or `allow`. An agent that ccu started goes by its agent name (`claude`, `codex-1`), and the same name on
both sides means two runs of it. A window the owner opened is `@claude-code` or `@codex`. Grok is `@grok`, only ever as
a sender. The server refuses anything else:

- Nobody can message Grok. Forge neither sends nor receives these.
- `@...` to an agent name doesn't exist here: that is what `hub.pairs` is for.
- `allow` doesn't exist when the sender is Grok, nor from an agent that ccu started into a window (only `off` and `ask`).
- Two runs can talk only if the same app started both. An agent that ccu started still can't start others.

`limits.messages` (1 to 100) is how many messages one run may send, and how many one window takes before its owner types
in it again. In an hour a window takes at most three times as many. A window gets messages only while its `messages` hook is installed. After ccu was stopped or updated, a Claude
Code window that sits idle can be woken again once it has finished its next turn.

## State

```json
{
  "me": "desktop",
  "computer": {"id": "pc_x", "version": "0.2.0"},
  "now": 1790000000.0,
  "locked": false, "revision": "ab12",
  "requests": [{"id": "req_x", "kind": "agent_start", "actor": "grok", "target": "claude",
                "expires": 1790000000.0, "raw": "<base64>"},
               {"id": "req_y", "kind": "change", "actor": "desktop", "target": "limits", "expires": 1790000000.0,
                "op": "limits", "changes": [{"op": "limits", "runs": 3}], "raw": "<base64>"}],
  "clients": {"grok": {"enabled": true, "expires_at": "2027-01-20T00:00:00+00:00", "loopback_only": false,
              "tiers": {"read": "ask", "control": "ask", "dangerous": "deny"}, "tools": {"type_text": "deny"}}},
  "tools": {"type_text": "control"},
  "phones": [{"id": "dev_x", "name": "Pixel", "added": 1790000000.0, "mark": "1a2b3c4d"}],
  "connect": [{"name": "codex", "label": "Codex", "found": true, "connected": false, "pending": false}],
  "hub": {
    "enabled": true, "reduced_protection": false, "any_folder": false, "isolated": false, "renew": false, "running": true, "problem": null,
    "agents": {"claude": {"kind": "claude", "label": "Claude Code", "enabled": true, "can": ["Edit files in its own copy", "..."]},
               "codex-1": {"kind": "codex", "label": "Codex (work)", "enabled": false, "can": []}},
    "projects": {"music-app": {"path": "C:\\code\\music-app", "tests": ["npm test"], "enabled": true}},
    "pairs": {"grok>claude": "ask", "claude-code>codex-1": "allow"},
    "talk": {"claude>codex-1": "allow", "claude>claude": "ask", "@grok>@claude-code": "ask"},
    "windows": {"claude-code": {"read": "allow", "change": "allow", "run": "ask"},
                "codex": {"read": "allow", "change": "allow", "run": "allow"}},
    "limits": {"runs": 2, "minutes": 30, "messages": 20}
  },
  "windows": [{"id": "win_x", "app": "claude-code", "folder": "music-app", "busy": false, "seen": 1790000000.0, "waiting": 1}],
  "hooks": [{"app": "claude-code", "label": "Claude Code", "found": true, "file": "C:\\Users\\you\\.claude\\settings.json", "problem": null,
             "ours": [{"id": "check", "events": ["PreToolUse"], "installed": true, "outdated": false, "pending": false, "last_ran": 1790000000.0},
                      {"id": "messages", "events": ["SessionStart", "UserPromptSubmit", "Stop"], "installed": false, "outdated": false,
                       "pending": true, "last_ran": null}],
             "others": [{"name": "format.js", "events": ["PostToolUse"]}]}],
  "steps": [{"id": "phone", "done": true}, {"id": "agent", "done": true}, {"id": "account", "done": false},
            {"id": "signin", "done": true, "agents": []}],
  "runs": [{"id": "run_x", "caller": "grok", "target": "claude", "project": "music-app", "status": "working",
            "started": 1790000000.0, "ends": 1790001800.0, "last": "Reading tests", "changes": 0, "messages": 2}],
  "remote": {"on": false, "until": null, "url": null, "pairing_until": null, "connected": false,
             "blocked": "Choose first how agents run: as you, or as a separate user of this computer. It's in ccu's Settings, under Protection", "problem": null},
  "screen": {"on": false, "level": null, "until": null, "blocked": null, "problem": null}
}
```

`steps` is what it takes until Claude Code can message an agent, in order. `account` is done once the owner chose how agents run. `ccu doctor` says the first one that isn't done.
`now` is this computer's clock; compare `expires`, `until` and `ends` with it, not with your own.
A waiting `change` has `changes`, the operations asked for (without a token's hash), and `op` too when it is one.
Its `target` is that name, or `3 changes`. A phone's `mark` tells two with one name apart; removal requests show it.
`hub.problem` is why no agent can start, such as other accounts being able to open ccu's files.
For `remote` and `screen`, `blocked` is why it can't be turned on; `problem` is why it last closed by itself.
`hub.windows` says what an app may do with its own tools in windows the owner opened: `read` (read files), `change`
(change files) and `run` (run commands, and everything else), each `allow`, `ask` or `deny`. It works only while that app's
`check` hook is installed. `windows` lists the windows ccu knows of; `waiting` is how many messages it still has to show,
and `busy` whether it is working. In `hooks`, `problem` is why the file can't be read, `outdated` that ccu's entry differs from
what it would write now (install again to fix), and `last_ran` when it last ran since ccu started. Codex runs a new or changed
hook only after its owner trusts it with `/hooks` in Codex; ccu can't see that, so show it until `last_ran` is set. A run's
`messages` counts what it sent and received.
Limits go up to 6 runs, 120 minutes and 100 messages. A pair whose caller is `grok` can be `off` or `ask`, never `allow`.

Request `raw` is UTF-8 JSON: `{v, computer, id, nonce, policy_revision, kind, actor, target, project,
message, limits, created, expires}`. Kinds: `tool`, `change`, `agent_start`, `agent_send`,
`agent_ask`, `agent_message`, `window_tool`, `hook_on`, `hook_off`, `pair_phone`, `remove_phone`, `remote_on`, `screen_on`,
`grok_sign_in`. In `agent_message` the actor and target are written as in `hub.talk`, `project` is the sender's project or empty, and
`limits` has `from` and `to` (a `run_` or `win_` id; `from` is empty when there is nobody to answer, as with Grok) and, for a message from a run, `started_by`: the app that started it. In `window_tool` the actor is the app, the target its tool, `project` the
window's folder as a full path (at most 300 characters) and the message the tool's input. In `hook_on` and `hook_off` the actor is `desktop`, the target is `<app>/<hook>` and the message says exactly what
changes in which file.
`limits.labels` has the owner's names for the agents of ccu's that the request is about: `{"codex-1": "Codex (work)"}`. A rename needs no phone, so show the exact name too when the owner approves. A `change` has one sentence per line in `message` and says in `limits.changes` how many there are; a line after those is a note. `ui/test/titles.json` lists what each kind is called, and the tests of both apps read it.
A `grok_sign_in`
message does not contain the code: the phone asks the owner to type the code shown in the browser, sends it as
`POST /v1/signin/lookup {code}` -> `{request}`, and then shows that request to sign.

When the owner changes a permission, waiting `change` requests stay if their message would still be word for word the
same and the settings they change are as they were, and waiting `tool` requests stay if that call still has to be asked. Every other waiting request is voided.

Run status: `awaiting_approval`, `denied`, `starting`, `working`, `waiting`, `done`, `failed`, `stopped`.
Optional fields: `why` (how it ended, or why the last text was refused; an agent's own words follow
"Claude Code said:" or "Codex said:") and `text: "awaiting_approval"` while a text to it waits for approval.
`changes` is how many files it changed so far. `POST /v1/stop` answers `{status:"done", failed}`; `failed` counts the
parts that reported a problem. ccu is locked in any case.

Known limits: the only key a run gets for ccu sends messages and nothing else, but Forge works as the owner with its own settings. If the
owner connected Forge to ccu, a Forge run started by another agent can use ccu's tools as `forge`. On Linux without
separate accounts, a program that clears its own environment and leaves its process group can outlive its run.

## Operations for `/v1/change`

`lock`, `unlock`, `client_add {name, token_sha256, preset?: ask, watch, readonly, trusted or deny, ttl_days?, loopback_only?, reset?}`,
`client_rules {name, tiers?, tools?, enabled?}` (rules: allow, ask, deny, and
for tools `default`), `client_remove {name}` (and what it could start), `hub {enabled}`, `agent_set {name, kind?, label?, enabled?}`,
`agent_remove {name}` (and who could start it), `project_set {name, path?, tests?, enabled?}`, `project_remove {name}`,
`pair_set {caller, target, mode: off, ask or allow}`, `limits {runs?, minutes?, messages?}`,
`talk_set {sender, receiver, mode: off, ask or allow}`, `window_rules {app, read?, change?, run?}` (allow, ask or deny),
`reduced_protection {on}` (agents run as the owner, and so does the server that Grok talks to, which ccu then starts only while
Grok is let in; `hub.isolated` says that a separate user runs them instead, and wins, and `hub.renew` that there is one which
has to be renewed after an update: until then nothing runs, also with `reduced_protection`), `any_folder {on}` (a program on this computer that starts an agent names the folder by its path; one that
comes from outside, like Grok, only gets the owner's `projects`, and so does Forge, which works in the real folder). With
`any_folder` a project that is off keeps agents out of every working copy of its repository, so taking it from the list or
giving it another path needs approval then. The server decides what needs approval; the UI never guesses.
A change that needs no approval ends every waiting one it contradicts, even if it sets what is set already.
