"""Tests for providers, key redaction, and settings."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.config import (  # noqa: E402
    Settings, load_settings, mask_key, redact, save_settings,
)
from interview_copilot.providers import (  # noqa: E402
    MockProvider, make_provider,
)


def test_make_provider_unknown_raises():
    try:
        make_provider("nope", "key")
    except ValueError as exc:
        assert "Unknown provider" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_make_provider_known_names():
    for name in ("gemini", "openai", "anthropic", "mock"):
        assert make_provider(name, "k").name == name


def test_mock_provider_records_calls_and_replies():
    mock = MockProvider()
    mock.replies = ["canned answer"]
    reply = mock.complete([{"role": "user", "content": "Hello?"}])
    assert reply == "canned answer"
    assert len(mock.calls) == 1
    assert mock.calls[0][0]["content"] == "Hello?"


def test_mock_provider_stream_yields_complete():
    mock = MockProvider()
    chunks = list(mock.stream([{"role": "user", "content": "hi"}]))
    assert len(chunks) == 1 and "Mock answer" in chunks[0]


def test_redact_removes_openai_style_key():
    text = "oops sk-abcdefgh12345678 leaked"
    assert "sk-abcdefgh12345678" not in redact(text)
    assert "[REDACTED_API_KEY]" in redact(text)


def test_redact_removes_gemini_style_key():
    text = "key=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123456"
    assert "AIzaSy" not in redact(text)


def test_redact_leaves_plain_text_alone():
    assert redact("hello world, no keys here") == "hello world, no keys here"


def test_mask_key_shows_last_four():
    assert mask_key("sk-abcdef1234") == "•" * 9 + "1234"
    assert mask_key("") == ""


def test_settings_env_wins_over_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key-123")
    settings = Settings(api_keys={"gemini": "file-key-456"})
    assert settings.api_key_for("gemini") == "env-key-123"
    assert settings.key_source("gemini") == "environment"


def test_settings_file_fallback_and_save_roundtrip(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    path = tmp_path / "settings.json"
    settings = Settings(provider="openai", api_keys={"openai": "file-key"})
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.provider == "openai"
    assert loaded.api_key_for("openai") == "file-key"
    assert loaded.key_source("openai") == "settings file"


def test_settings_rejects_bad_provider_and_style(tmp_path):
    settings = Settings.from_dict({"provider": "nope", "answer_style": "wild"})
    assert settings.provider == "gemini"
    assert settings.answer_style == "concise"


def test_settings_opacity_clamped():
    assert Settings(overlay_opacity=2.0).overlay_opacity == 1.0
    assert Settings.from_dict({"overlay_opacity": 0.05}).overlay_opacity == 0.3
