"""Unit tests for FAULTLINE configuration and secret redaction."""

from faultline.config import FaultlineSettings
from faultline.logging import redact_secrets


def test_default_settings_are_local_and_bounded() -> None:
    settings = FaultlineSettings()
    assert settings.llm.provider == "deterministic"
    assert settings.budget.max_iterations == 8
    assert settings.budget.allow_untrusted_host_fallback is False


def test_redact_secrets_masks_credentials() -> None:
    raw = "connecting with password=supersecret api_key: tok_12345 user=alice"
    redacted = redact_secrets(raw)
    assert "supersecret" not in redacted
    assert "tok_12345" not in redacted
    assert "user=alice" in redacted
