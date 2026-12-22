# ccu app API (v1)

One JSON API, two doors:

- **Desktop:** `http://127.0.0.1:<port>` (port and `desktop_token` in `~/.ccu/config.yaml`),
  `Authorization: Bearer <desktop token>`. Never send an `Origin` header: call it
  from the Electron main process, not a page. Can read, tighten, deny and *ask*.
- **Phone:** `https://<tailscale ip>:8834`, self-signed certificate pinned by the
  SHA-256 of its DER bytes. Can also approve, with a signature.

Errors are `{"error": "plain words"}` with a 4xx status. Two come from the web framework and say
`{"detail": ...}` instead: 404 for an unknown path and 422 for a query parameter of the wrong type.
The phone door takes bodies up to 64 KiB.

Both doors refuse a `Host` that isn't theirs (421) and any `Origin` (403). The desktop door's names are
`127.0.0.1:<port>`, `localhost:<port>` and whatever the owner allowed; the phone door takes only an IP address.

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
| `GET /v1/audit?limit=` | `{entries: [{ts, client, tool, outcome, reason, args}]}` newest first |
| `POST /v1/change <op>` | `{status:"done"}` or `{status:"awaiting_approval", id}` |
| `POST /v1/change {changes: [<op>, ...]}` | 1 to 20 operations, all or nothing, with one approval that lists everything they allow |
| `GET /v1/requests/{id}` | `{status: awaiting_approval, approved, denied, voided or expired}` |
| `POST /v1/stop` | Emergency stop. No fingerprint |
| `GET /v1/runs/{id}/output?after=<cursor>` | `{items:[{n, kind, text}], next, done}`. Untrusted text |
| `POST /v1/runs/{id}/stop` | `{status:"done"}` |
| `POST /v1/remote {on, minutes}` | Public access for Grok. On needs approval, max 480 minutes |
| `POST /v1/remote/pairing` | Lets a new Grok sign-in start for 10 minutes. Only while remote access is on |
| `POST /v1/remote/disconnect` | Signs Grok out everywhere. No approval needed |
| `POST /v1/screen {on, level, minutes}` | `level` is `look` or `control`. On needs approval, max 15 minutes |

Desktop only: `GET /v1/runs/{id}/patch`, the run's changes as `text/plain`, byte for byte, to apply with
`git apply` (untrusted; 400 says why if there is no patch); `POST /v1/connect {name: codex or forge, on?: true or false}`,
below; `POST /v1/requests/{id}/deny`; `POST /v1/pair/start` -> `{code, expires, computer,
host (null if Tailscale is off), port, fingerprint}`; `POST /v1/devices/{id}/remove`;
`GET /v1/setup` -> `{items:[{id, name, type: cli or app, found, version, signed_in (true, false or null),
detail, actions:[{id, label, command}]}]}`; `POST /v1/setup/{action id}` -> `{status:"started"}`,
progress shows up in the next `GET /v1/setup` as `busy` and `last_result`.

Phone only: `POST /v1/requests/{id}/resolve {decision: approve or deny, signature}`.
Signature input: `ccu-approval-v1\n` + decision + `\n` + the 32 raw bytes of SHA-256(raw).
Approve uses the approval key, deny the session key.

### Connecting Codex and Forge

`POST /v1/connect {"name": "codex"}` asks for a token that works on this computer only and may use no desktop or
browser tool, and answers `{status:"awaiting_approval", id}`. Once approved, ccu writes `[mcp_servers.ccu]` in Codex's
`config.toml` (`CODEX_HOME` is honoured) and changes nothing else in it. If that can't be done safely the answer is a
400, or the approval is refused, and nothing changes. For `forge` the answer also has `url` and `token`, once, for the
owner to paste; the token works after the approval. Connecting again starts from no permissions. Asking again withdraws the earlier request. `"on": false` ends it at
once: `{status:"done"}`.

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
    "enabled": true, "reduced_protection": false, "isolated": false, "running": true, "problem": null,
    "agents": {"claude": {"kind": "claude", "label": "Claude Code", "enabled": true, "can": ["Edit files in its own copy", "..."]},
               "codex-1": {"kind": "codex", "label": "Codex (work)", "enabled": false, "can": []}},
    "projects": {"music-app": {"path": "C:\\code\\music-app", "tests": ["npm test"], "enabled": true}},
    "pairs": {"grok>claude": "ask", "claude-code>codex-1": "allow"},
    "limits": {"runs": 2, "minutes": 30}
  },
  "runs": [{"id": "run_x", "caller": "grok", "target": "claude", "project": "music-app", "status": "working",
            "started": 1790000000.0, "ends": 1790001800.0, "last": "Reading tests", "changes": 0}],
  "remote": {"on": false, "until": null, "url": null, "pairing_until": null, "connected": false,
             "blocked": "Needs the separate account. Run ccu isolate", "problem": null},
  "screen": {"on": false, "level": null, "until": null, "blocked": null, "problem": null}
}
```

`now` is this computer's clock; compare `expires`, `until` and `ends` with it, not with your own.
A waiting `change` has `changes`, the operations asked for (without a token's hash), and `op` too when it is one.
Its `target` is that name, or `3 changes`. A phone's `mark` tells two with one name apart; removal requests show it.
`hub.problem` is why no agent can start, such as other accounts being able to open ccu's files.
For `remote` and `screen`, `blocked` is why it can't be turned on; `problem` is why it last closed by itself.
Limits go up to 6 runs and 120 minutes. A pair whose caller is `grok` can be `off` or `ask`, never `allow`.

Request `raw` is UTF-8 JSON: `{v, computer, id, nonce, policy_revision, kind, actor, target, project,
message, limits, created, expires}`. Kinds: `tool`, `change`, `agent_start`, `agent_send`,
`agent_ask`, `pair_phone`, `remove_phone`, `remote_on`, `screen_on`, `grok_sign_in`. A `grok_sign_in`
message does not contain the code: the phone asks the owner to type the code shown in the browser, sends it as
`POST /v1/signin/lookup {code}` -> `{request}`, and then shows that request to sign.

When the owner changes a permission, waiting `change` requests stay if their message would still be word for word the
same, and waiting `tool` requests stay if that call still has to be asked. Every other waiting request is voided.

Run status: `awaiting_approval`, `denied`, `starting`, `working`, `waiting`, `done`, `failed`, `stopped`.
Optional fields: `why` (how it ended, or why the last text was refused; an agent's own words follow
"Claude Code said:" or "Codex said:") and `text: "awaiting_approval"` while a text to it waits for approval.
`changes` is how many files it changed so far. `POST /v1/stop` answers `{status:"done", failed}`; `failed` counts the
parts that reported a problem. ccu is locked in any case.

Known limits: a run that ccu starts gets no token for ccu, but Forge works as the owner with its own settings. If the
owner connected Forge to ccu, a Forge run started by another agent can use ccu's tools as `forge`. On Linux without
separate accounts, a program that clears its own environment and leaves its process group can outlive its run.

## Operations for `/v1/change`

`lock`, `unlock`, `client_add {name, token_sha256, preset?: ask, watch, readonly, trusted or deny, ttl_days?, loopback_only?, reset?}`,
`client_rules {name, tiers?, tools?, enabled?}` (rules: allow, ask, deny, and
for tools `default`), `client_remove {name}` (and what it could start), `hub {enabled}`, `agent_set {name, kind?, label?, enabled?}`,
`agent_remove {name}` (and who could start it), `project_set {name, path?, tests?, enabled?}`, `project_remove {name}`,
`pair_set {caller, target, mode: off, ask or allow}`, `limits {runs?, minutes?}`,
`reduced_protection {on}`. The server decides what needs approval; the UI never guesses.
