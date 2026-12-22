"""Calls to the server's inner doors, signed the way ccu's own programs sign them."""

import json

from claude_computer_use import config, proof


def call(client, role, method, path, body=None, headers=None, token=None):
    raw = b"" if body is None else json.dumps(body).encode()
    _nonce, mine = proof.sign(token or config.role_token(role), method, path, raw)
    return client.request(method, path, content=raw, headers={"Content-Type": "application/json", **mine, **(headers or {})})
