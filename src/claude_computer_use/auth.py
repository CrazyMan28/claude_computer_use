"""Bearer-token helpers. HTTP requests are resolved to a client by
``security.policy.resolve_client``; this module only checks the Chrome
extension's WebSocket, which has its own token."""

import hmac
from typing import Optional

from fastapi import WebSocket

from claude_computer_use.config import role_token
from claude_computer_use.native_host import ALLOWED_ORIGINS


def _token_ok(token: Optional[str]) -> bool:
    return bool(token) and hmac.compare_digest(token.encode(), role_token("extension").encode())


def _bearer_from_header(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1]


def ws_ok(websocket: WebSocket) -> bool:
    """WebSocket scopes bypass the HTTP middleware — checked at the endpoint.

    Chrome runs on this PC, so anything remote or proxied is refused."""
    from claude_computer_use.security import policy

    peer = websocket.client.host if websocket.client else None
    if not policy.is_local(peer, websocket.headers):
        return False
    origin = websocket.headers.get("origin")
    if origin and f"{origin}/" not in ALLOWED_ORIGINS:  # any other page or extension
        return False
    if _token_ok(_bearer_from_header(websocket.headers.get("Authorization"))):
        return True
    return _token_ok(websocket.query_params.get("token"))
