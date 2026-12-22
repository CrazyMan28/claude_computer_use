"""How ccu's own programs on this computer and its server know each other.

While ccu is away, any program on the computer can take its port. So nobody sends
a token there. Both sides sign what they say with it instead: a stranger learns
nothing from a request, and nothing a stranger answers is believed.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import secrets
import threading
import time
from typing import Mapping, Optional

PROOF, NONCE, WHEN, BODY = "x-ccu-proof", "x-ccu-nonce", "x-ccu-time", "x-ccu-body"
FRESH = 60  # seconds a request is good for
_used: dict[str, float] = {}
_lock = threading.Lock()


class Stranger(ConnectionError):
    """Something answered on ccu's port that isn't ccu."""


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _mac(token: str, *parts: str) -> str:
    return hmac.new(token.encode(), "\n".join(parts).encode(), hashlib.sha256).hexdigest()


def sign(token: str, method: str, path: str, raw: bytes, now: Optional[float] = None) -> tuple[str, dict[str, str]]:
    """(nonce, headers) for one request."""
    nonce, when, body = secrets.token_hex(16), str(int(time.time() if now is None else now)), digest(raw)
    return nonce, {NONCE: nonce, WHEN: when, BODY: body, PROOF: _mac(token, "ask", method, path, nonce, when, body)}


def accept(token: str, method: str, path: str, headers: Mapping[str, str]) -> Optional[str]:
    """The nonce of a request from someone who has this token, once. The caller still compares the body."""
    nonce, when, body, proof = (headers.get(k) or "" for k in (NONCE, WHEN, BODY, PROOF))
    if not token or not hmac.compare_digest(proof.encode(), _mac(token, "ask", method, path, nonce, when, body).encode()):
        return None
    now = time.time()
    if abs(now - int(when)) > FRESH:  # signed, so it is a number
        return None
    with _lock:
        for n in [n for n, t in _used.items() if now - t > 2 * FRESH + 1]:
            del _used[n]
        if nonce in _used:
            return None
        _used[nonce] = now
    return nonce


def answer(token: str, nonce: str, status: int, raw: bytes) -> str:
    return _mac(token, "answer", nonce, str(status), digest(raw))


def ask(port: int, token: str, method: str, path: str, raw: bytes, timeout: float) -> tuple[int, bytes]:
    """One request to ccu on this computer: (status, body).

    ConnectionError when nobody answers, and Stranger when it isn't ccu. Says hello
    first, on the same connection, so that a stranger doesn't get to see the request."""
    if not token:
        raise ConnectionError("ccu isn't set up")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=min(timeout, 10))  # and never through a proxy
    try:
        conn.connect()
        conn.auto_open = 0  # a new connection could end at someone else
        status, out = 0, b""
        for method_, path_, raw_ in (("POST", f"/{path.split('/')[1]}/hello", b""), (method, path, raw)):
            nonce, headers = sign(token, method_, path_, raw_)
            conn.request(method_, path_, raw_, {"Content-Type": "application/json", **headers})
            r = conn.getresponse()
            status, out = r.status, r.read()
            if not hmac.compare_digest((r.getheader(PROOF) or "").encode(), answer(token, nonce, status, out).encode()):
                raise Stranger("another program answers on ccu's port")
            if conn.sock:
                conn.sock.settimeout(timeout)
        return status, out
    except Stranger:
        raise
    except OSError as exc:
        raise ConnectionError(str(exc) or type(exc).__name__) from None
    except http.client.NotConnected:
        raise ConnectionError("ccu closed the connection") from None
    except (http.client.HTTPException, ValueError):
        raise Stranger("another program answers on ccu's port") from None
    finally:
        conn.close()
