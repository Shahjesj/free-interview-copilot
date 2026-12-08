"""Settings: load/save from a local JSON file and environment variables.

API keys are NEVER stored in code and NEVER written to logs. They live in
``~/.config/free-interview-copilot/settings.json`` (created by the settings
panel) or in environment variables, which take priority.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "free-interview-copilot"

PROVIDERS = ("gemini", "openai", "anthropic")
DEFAULT_MODELS = {
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
}
ENV_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
ANSWER_STYLES = ("concise", "detailed", "code-first")

# Anything that looks like a key must never appear in a log line.
_KEY_LIKE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{10,}|sk-ant-[A-Za-z0-9_\-]{8,})"
)


def redact(text: str) -> str:
    """Replace anything that looks like an API key with a placeholder."""
    if not isinstance(text, str):
        return text
    return _KEY_LIKE.sub("[REDACTED_API_KEY]", text)


def mask_key(key: str) -> str:
    """Show only the last 4 characters of a key, e.g. ``••••1234``."""
    if not key:
        return ""
    if len(key) <= 4:
        return "•" * len(key)
    return "•" * (len(key) - 4) + key[-4:]


@dataclass
class Settings:
    provider: str = "gemini"
    models: dict = field(default_factory=lambda: dict(DEFAULT_MODELS))
    api_keys: dict = field(default_factory=dict)  # provider -> key (file only)
    language: str = "en"
    answer_style: str = "concise"
    whisper_model: str = "tiny"
    mic_device: int | None = None
    overlay_opacity: float = 0.92
    overlay_click_through: bool = False
    hotkey_toggle: str = "ctrl+shift+h"
    hotkey_answer: str = "ctrl+shift+a"

    def __post_init__(self):
        self.overlay_opacity = min(1.0, max(0.3, float(self.overlay_opacity)))
        merged = dict(DEFAULT_MODELS)
        merged.update(self.models or {})
        self.models = merged

    def model_for(self, provider: str | None = None) -> str:
        return self.models.get(provider or self.provider,
                               DEFAULT_MODELS.get(provider or self.provider, ""))

    def api_key_for(self, provider: str | None = None) -> str:
        """Environment variable wins; the settings file is the fallback."""
        provider = provider or self.provider
        env_key = os.environ.get(ENV_KEYS.get(provider, ""), "")
        if env_key:
            return env_key
        return self.api_keys.get(provider, "")

    def key_source(self, provider: str | None = None) -> str:
        provider = provider or self.provider
        if os.environ.get(ENV_KEYS.get(provider, "")):
            return "environment"
        if self.api_keys.get(provider):
            return "settings file"
        return "none"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        known = {f for f in cls.__dataclass_fields__}
        clean = {k: v for k, v in data.items() if k in known}
        settings = cls(**clean)
        # Merge model defaults so a missing entry never breaks a provider.
        merged = dict(DEFAULT_MODELS)
        merged.update(settings.models or {})
        settings.models = merged
        if settings.provider not in PROVIDERS:
            settings.provider = "gemini"
        if settings.answer_style not in ANSWER_STYLES:
            settings.answer_style = "concise"
        settings.overlay_opacity = min(1.0, max(0.3, float(settings.overlay_opacity)))
        return settings


def default_settings_path() -> Path:
    return Path.home() / ".config" / APP_NAME / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    path = path or default_settings_path()
    if not path.exists():
        return Settings()
    try:
        return Settings.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, OSError, TypeError, ValueError):
        return Settings()


def save_settings(settings: Settings, path: Path | None = None) -> Path:
    path = path or default_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)  # keys live here — owner read/write only
    except OSError:
        pass
    return path
