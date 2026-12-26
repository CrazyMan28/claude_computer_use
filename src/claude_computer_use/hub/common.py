"""What the parts of the hub share."""

from __future__ import annotations

import json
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


# ------------------------------------------------------------------ settings of other apps

def only_once(pairs: list) -> dict:
    """For json.loads: a file that names something twice could mean either."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a name is in it twice")
    return out


def same_style(text: str, data: dict) -> str:
    """``data`` written the way ``text`` was: with its indent and its line ends."""
    indent = re.search(r"\n([ \t]+)\"", text)
    body = json.dumps(data, indent=indent[1] if indent else 2, ensure_ascii=False, allow_nan=False) + "\n"
    return body.replace("\n", "\r\n") if "\r\n" in text else body
