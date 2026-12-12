"""Configurable capture policies and secret redaction for runtime tracing."""

import os
import re
from collections.abc import Mapping

from pydantic import BaseModel, Field

from faultline.logging import redact_secrets

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "auth",
    "credential",
    "private_key",
    "dsn",
    "cookie",
    "session",
    "environ",
    "email",
    "phone",
    "ssn",
)

_DSN_CRED_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)([^@\s/]+)(@)")
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9\-._~+/]+=*")


class TraceCapturePolicy(BaseModel):
    """Controls what runtime trace data may be collected and bounded sizes."""

    capture_calls: bool = True
    capture_returns: bool = True
    capture_exceptions: bool = True
    capture_locals: bool = False
    allowed_local_names: list[str] = Field(default_factory=list)
    include_path_prefixes: list[str] = Field(default_factory=list)
    max_locals_per_event: int = Field(default=6, ge=0, le=32)
    max_value_length: int = Field(default=120, ge=16, le=1000)
    max_events: int = Field(default=400, ge=10, le=5000)
    max_call_depth: int = Field(default=25, ge=1, le=200)


class SensitiveDataFilter:
    """Redacts credentials, environment dicts, and PII from captured runtime values."""

    @staticmethod
    def is_sensitive_key(name: str) -> bool:
        """Return True if a variable name appears to hold secrets or personal data."""
        lowered = name.lower()
        return any(tok in lowered for tok in _SENSITIVE_KEY_TOKENS)

    @classmethod
    def sanitize_text(cls, text: str, *, max_length: int = 120) -> tuple[str, bool]:
        """Redact credential patterns in text and truncate safely."""
        cleaned = redact_secrets(text)
        cleaned = _DSN_CRED_RE.sub(r"\1[REDACTED]\3", cleaned)
        cleaned = _BEARER_RE.sub(r"\1 [REDACTED]", cleaned)
        was_redacted = cleaned != text
        if len(cleaned) > max_length:
            cleaned = cleaned[: max_length - 3] + "..."
        return cleaned, was_redacted

    @classmethod
    def sanitize_value(cls, value: object, *, max_length: int = 120) -> tuple[str, bool]:
        """Convert an arbitrary Python object to a bounded, redacted preview string."""
        if isinstance(value, os._Environ):
            return "<REDACTED:environ>", True
        try:
            raw = repr(value)
        except Exception:  # noqa: BLE001 - untrusted objects may raise inside __repr__
            return "<unprintable>", False
        return cls.sanitize_text(raw, max_length=max_length)

    @classmethod
    def sanitize_locals(
        cls,
        frame_locals: Mapping[str, object],
        policy: TraceCapturePolicy,
    ) -> tuple[dict[str, str], int]:
        """Filter and redact frame local variables according to policy."""
        if not policy.capture_locals or policy.max_locals_per_event == 0:
            return {}, 0

        allowed = set(policy.allowed_local_names)
        captured: dict[str, str] = {}
        redacted_count = 0

        for key, val in frame_locals.items():
            if key.startswith("__"):
                continue
            if allowed and key not in allowed:
                continue
            if cls.is_sensitive_key(key):
                redacted_count += 1
                if len(captured) < policy.max_locals_per_event:
                    captured[key] = "[REDACTED]"
                continue
            if len(captured) >= policy.max_locals_per_event:
                break
            preview, val_redacted = cls.sanitize_value(val, max_length=policy.max_value_length)
            if val_redacted:
                redacted_count += 1
            captured[key] = preview

        return captured, redacted_count
