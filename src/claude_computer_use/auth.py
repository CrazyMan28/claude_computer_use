"""Bearer-token helpers. HTTP requests are resolved to a client by
``security.policy.resolve_client``; this module only checks the Chrome
extension's WebSocket, which uses the config.yaml token."""

import hmac
from typing import Optional

from fastapi import WebSocket

from claude_computer_use.config import get_bearer_token


def _token_ok(token: Optional[str]) -> bool:
    return bool(token) and hmac.compare_digest(token, get_bearer_token())


def _bearer_from_header(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


def ws_ok(websocket: WebSocket) -> bool:
    """WebSocket scopes bypass the HTTP middleware — checked at the endpoint."""
    if _token_ok(_bearer_from_header(websocket.headers.get("Authorization"))):
        return True
    return _token_ok(websocket.query_params.get("token"))
