"""What the parts of the hub share."""

from __future__ import annotations

import re

_SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|\bccu[ar]?_[A-Za-z0-9_-]{20,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_\w{20,}|\bxox[abprs]-[\w-]{10,}|\bxai-[A-Za-z0-9]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}|\beyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]*"
    r"|(?i:(?<=bearer )[\w.~+/=-]{16,})", re.S)


class HubError(Exception):
    """Refused. The message is safe for the calling agent to read."""


class Unreadable(HubError):
    """ccu's settings can't be read right now."""


def redact(text: str) -> str:
    return _SECRETS.sub("[hidden]", text)
