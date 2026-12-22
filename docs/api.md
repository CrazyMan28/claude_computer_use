# ccu app API (v1)

One JSON API, two doors:

- **Desktop:** `http://127.0.0.1:<port>` (port and `desktop_token` in `~/.ccu/config.yaml`),
  `Authorization: Bearer <desktop token>`. Never send an `Origin` header: call it
  from the Electron main process, not a page. Can read, tighten, deny and *ask*.
- **Phone:** `https://<tailscale ip>:8834`, self-signed certificate pinned by the
  SHA-256 of its DER bytes. Can also approve, with a signature.

Errors are `{"error": "plain words"}` with a 4xx status. Bodies up to 64 KiB.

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
| `GET /v1/requests/{id}` | `{status: awaiting_approval, approved, denied, voided or expired}` |
| `POST /v1/stop` | Emergency stop. No fingerprint |
| `GET /v1/runs/{id}/output?after=<cursor>` | `{items:[{n, kind, text}], next, done}`. Untrusted text |
| `GET /v1/runs/{id}/patch` | The run's changes as plain text, to apply yourself. Untrusted |
| `POST /v1/runs/{id}/stop` | `{status:"done"}` |
| `POST /v1/remote {on, minutes}` | Public access for Grok. On needs approval, max 480 minutes |
| `POST /v1/remote/pairing` | Lets a new Grok sign-in start for 10 minutes. Only while remote access is on |
| `POST /v1/remote/disconnect` | Signs Grok out everywhere. No approval needed |
| `POST /v1/screen {on, level, minutes}` | `level` is `look` or `control`. On needs approval, max 15 minutes |

Desktop only: `POST /v1/requests/{id}/deny`; `POST /v1/pair/start` -> `{code, expires, computer,
host (null if Tailscale is off), port, fingerprint}`; `POST /v1/devices/{id}/remove`;
`GET /v1/setup` -> `{items:[{id, name, type: cli or app, found, version, signed_in (true, false or null),
detail, actions:[{id, label, command}]}]}`; `POST /v1/setup/{action id}` -> `{status:"started"}`,
progress shows up in the next `GET /v1/setup` as `busy` and `last_result`.

Phone only: `POST /v1/requests/{id}/resolve {decision: approve or deny, signature}`.
Signature input: `ccu-approval-v1\n` + decision + `\n` + the 32 raw bytes of SHA-256(raw).
Approve uses the approval key, deny the session key.

## State

```json
{
  "me": "desktop",
  "computer": {"id": "pc_x", "version": "0.2.0"},
  "locked": false, "revision": "ab12",
  "requests": [{"id": "req_x", "kind": "agent_start", "actor": "grok", "target": "claude",
                "expires": 1790000000.0, "raw": "<base64>"}],
  "clients": {"grok": {"enabled": true, "expires_at": "2027-01-20T00:00:00+00:00", "loopback_only": false,
              "tiers": {"read": "ask", "control": "ask", "dangerous": "deny"}, "tools": {"type_text": "deny"}}},
  "tools": {"type_text": "control"},
  "phones": [{"id": "dev_x", "name": "Pixel", "added": 1790000000.0}],
  "hub": {
    "enabled": true, "reduced_protection": false, "isolated": false, "running": true,
    "agents": {"claude": {"kind": "claude", "label": "Claude Code", "enabled": true, "can": ["Edit files in its own copy", "..."]},
               "codex-1": {"kind": "codex", "label": "Codex (work)", "enabled": false, "can": []}},
    "projects": {"music-app": {"path": "C:\\code\\music-app", "tests": ["npm test"], "enabled": true}},
    "pairs": {"grok>claude": "ask", "claude-code>codex-1": "allow"},
    "limits": {"runs": 2, "minutes": 30}
  },
  "runs": [{"id": "run_x", "caller": "grok", "target": "claude", "project": "music-app", "status": "working",
            "started": 1790000000.0, "ends": 1790001800.0, "last": "Reading tests"}],
  "remote": {"on": false, "until": null, "url": null, "pairing_until": null, "connected": false,
             "blocked": "Needs the separate account. Run ccu isolate", "problem": null},
  "screen": {"on": false, "level": null, "until": null, "blocked": null, "problem": null}
}
```

`blocked` is why it can't be turned on; `problem` is why it last closed by itself.
Limits go up to 6 runs and 120 minutes. A pair whose caller is `grok` can be `off` or `ask`, never `allow`.

Request `raw` is UTF-8 JSON: `{v, computer, id, nonce, policy_revision, kind, actor, target, project,
message, limits, created, expires}`. Kinds: `tool`, `change`, `agent_start`, `agent_send`,
`agent_ask`, `pair_phone`, `remove_phone`, `remote_on`, `screen_on`, `grok_sign_in`. A `grok_sign_in`
message does not contain the code: the phone asks the owner to type the code shown in the browser, sends it as
`POST /v1/signin/lookup {code}` -> `{request}`, and then shows that request to sign.

Run status: `starting`, `working`, `waiting`, `done`, `failed`, `stopped`.

## Operations for `/v1/change`

`lock`, `unlock`, `client_rules {name, tiers?, tools?, enabled?}` (rules: allow, ask, deny, and
for tools `default`), `client_remove {name}`, `hub {enabled}`, `agent_set {name, kind?, label?, enabled?}`,
`agent_remove {name}`, `project_set {name, path?, tests?, enabled?}`, `project_remove {name}`,
`pair_set {caller, target, mode: off, ask or allow}`, `limits {runs?, minutes?}`,
`reduced_protection {on}`. The server decides what needs approval; the UI never guesses.
