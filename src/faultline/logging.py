"""Structured logging with baseline secret redaction."""

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

_SECRET_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|dsn|authorization)\s*[:=]\s*['\"]?([^\s,;'\"]+)['\"]?"
)


def redact_secrets(text: str) -> str:
    """Mask common credential patterns before writing logs or model context."""
    return _SECRET_PATTERN.sub(r"\1=[REDACTED]", text)


class JsonFormatter(logging.Formatter):
    """Emit structured single-line JSON log records with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        extra_data = getattr(record, "structured", None)
        if isinstance(extra_data, dict):
            payload["data"] = {
                k: redact_secrets(str(v)) if isinstance(v, str) else v
                for k, v in extra_data.items()
            }
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for FAULTLINE."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("faultline")
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    root.propagate = False
