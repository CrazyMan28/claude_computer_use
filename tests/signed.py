"""Calls to the server's inner doors, signed the way ccu's own programs sign them."""

import json

import httpx

from claude_computer_use import config, proof


def call(client, role, method, path, body=None, headers=None, token=None):
    raw = b"" if body is None else json.dumps(body).encode()
    _nonce, mine = proof.sign(token or config.role_token(role), method, path, raw)
    return client.request(method, path, content=raw, headers={"Content-Type": "application/json", **mine, **(headers or {})})


class As(httpx.Auth):
    """Signs everything a test client says: ``client.auth = As("desktop")``."""

    requires_request_body = True

    def __init__(self, role):
        self.role = role

    def auth_flow(self, request):
        _nonce, mine = proof.sign(config.role_token(self.role), request.method, request.url.raw_path.decode(), request.content)
        request.headers.update(mine)
        yield request
