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
QUESTION_STRICTNESS_LEVELS = ("strict", "balanced", "lenient")

# Whisper's supported languages (code, display name) — the common set
# offered in the session language dropdown. Transcription and answers
# both follow the chosen language.
WHISPER_LANGUAGES = [
    ("en", "English"), ("zh", "Chinese"), ("de", "German"),
    ("es", "Spanish"), ("ru", "Russian"), ("ko", "Korean"),
    ("fr", "French"), ("ja", "Japanese"), ("pt", "Portuguese"),
    ("tr", "Turkish"), ("pl", "Polish"), ("ca", "Catalan"),
    ("nl", "Dutch"), ("ar", "Arabic"), ("sv", "Swedish"),
    ("it", "Italian"), ("id", "Indonesian"), ("hi", "Hindi"),
    ("fi", "Finnish"), ("vi", "Vietnamese"), ("he", "Hebrew"),
    ("uk", "Ukrainian"), ("el", "Greek"), ("ms", "Malay"),
    ("cs", "Czech"), ("ro", "Romanian"), ("da", "Danish"),
    ("hu", "Hungarian"), ("ta", "Tamil"), ("no", "Norwegian"),
    ("th", "Thai"), ("ur", "Urdu"), ("hr", "Croatian"),
    ("bg", "Bulgarian"), ("lt", "Lithuanian"), ("la", "Latin"),
    ("mi", "Maori"), ("ml", "Malayalam"), ("cy", "Welsh"),
    ("sk", "Slovak"), ("te", "Telugu"), ("fa", "Persian"),
    ("lv", "Latvian"), ("bn", "Bengali"), ("sr", "Serbian"),
    ("az", "Azerbaijani"), ("sl", "Slovenian"), ("kn", "Kannada"),
    ("et", "Estonian"), ("mk", "Macedonian"), ("eu", "Basque"),
    ("is", "Icelandic"), ("hy", "Armenian"), ("ne", "Nepali"),
    ("mn", "Mongolian"), ("bs", "Bosnian"), ("kk", "Kazakh"),
    ("sq", "Albanian"), ("sw", "Swahili"), ("gl", "Galician"),
    ("mr", "Marathi"), ("pa", "Punjabi"), ("si", "Sinhala"),
    ("km", "Khmer"), ("sn", "Shona"), ("yo", "Yoruba"),
    ("so", "Somali"), ("af", "Afrikaans"), ("oc", "Occitan"),
    ("ka", "Georgian"), ("be", "Belarusian"), ("xh", "Xhosa"),
    ("zu", "Zulu"), ("ha", "Hausa"), ("su", "Sundanese"),
    ("jw", "Javanese"), ("yue", "Cantonese"),
]
LANGUAGE_NAMES = dict(WHISPER_LANGUAGES)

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
    answer_only_questions: bool = True
    question_strictness: str = "balanced"
    # -- Parakeet-style session options ------------------------------------
    auto_answer: bool = True
    save_transcripts: bool = True
    session_provider: str = ""  # empty = use `provider`
    session_model: str = ""  # empty = provider's default model
    loopback_device: int | None = None  # system-audio device for interviewer
    resume_text: str = ""
    resume_source: str = ""
    job_description: str = ""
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
        if settings.question_strictness not in QUESTION_STRICTNESS_LEVELS:
            settings.question_strictness = "balanced"
        settings.answer_only_questions = bool(settings.answer_only_questions)
        if settings.session_provider and \
                settings.session_provider not in PROVIDERS + ("mock",):
            settings.session_provider = ""
        settings.auto_answer = bool(settings.auto_answer)
        settings.save_transcripts = bool(settings.save_transcripts)
        if settings.language not in LANGUAGE_NAMES:
            settings.language = "en"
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
