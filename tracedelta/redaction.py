"""Redaction — strip secret / token-like values before storage or display.

A shared evidence cache must never become a side channel that leaks secrets an
operator would not otherwise see. Redaction runs at *compile time* (before the
excerpt is persisted), so raw secrets never reach the SQLite store, and is
idempotent so redacted text stays redacted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Ordered: earlier patterns win. Each is (name, compiled regex, replacement).
_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "«redacted:email»"),
    # Authorization: Bearer <token>
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+"), "Bearer «redacted:token»"),
    # AWS access key id
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "«redacted:aws_key»"),
    # Common provider secret prefixes: sk-, pk_, rk_, ghp_, xoxb-, etc.
    (
        "api_key",
        re.compile(r"\b(?:sk|pk|rk|ghp|gho|ghs|xoxb|xoxp|AIza)[-_][A-Za-z0-9\-_]{12,}\b"),
        "«redacted:api_key»",
    ),
    # JWT (three base64url segments)
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),
        "«redacted:jwt»",
    ),
    # key=value / "token": "value" style secrets
    (
        "kv_secret",
        re.compile(
            r"(?i)\b(password|passwd|secret|token|api[_-]?key|apikey|authorization|auth[_-]?token"
            r"|access[_-]?key|private[_-]?key|client[_-]?secret)\b"
            r"(\s*[=:]\s*)"
            r"(\"?)([^\s\"',}]{4,})(\3)"
        ),
        r"\1\2\3«redacted:secret»\5",
    ),
    # 16-digit card-like number
    ("card", re.compile(r"\b(?:\d[ -]?){15}\d\b"), "«redacted:card»"),
    # Long hex blobs (>=40) — session ids / raw keys. Threshold is 40 so that
    # 32-char trace ids and 16-char span ids stay VISIBLE: they are references an
    # investigator must be able to follow, not secrets.
    ("hexblob", re.compile(r"\b[0-9a-fA-F]{40,}\b"), "«redacted:hex»"),
]


@dataclass
class RedactionResult:
    text: str
    applied: list[str]  # names of patterns that fired


def redact(text: str | None) -> RedactionResult:
    if not text:
        return RedactionResult(text=text or "", applied=[])
    applied: list[str] = []
    out = text
    for name, pattern, repl in _PATTERNS:
        new = pattern.sub(repl, out)
        if new != out:
            applied.append(name)
            out = new
    # de-dup while preserving order
    seen: set[str] = set()
    uniq = [a for a in applied if not (a in seen or seen.add(a))]
    return RedactionResult(text=out, applied=uniq)


def redact_text(text: str | None) -> str:
    return redact(text).text
