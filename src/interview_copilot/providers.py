"""Pluggable LLM providers — Gemini, OpenAI, Anthropic — plus a mock.

Every provider talks the same interface so the answer pipeline never cares
which AI the user picked. Keys are read from the environment or the settings
file and are NEVER logged; all error text passes through ``redact()``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import requests

from .config import DEFAULT_MODELS, redact

TIMEOUT = 30


class ProviderError(Exception):
    """Raised when an LLM call fails; message is always redacted."""


@dataclass
class ProviderInfo:
    name: str
    model: str
    key_present: bool
    key_source: str


class LLMProvider:
    """Common interface every provider implements."""

    name = "base"

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key or ""
        self.model = model or DEFAULT_MODELS.get(self.name, "")

    def info(self, key_source: str = "unknown") -> ProviderInfo:
        return ProviderInfo(self.name, self.model, bool(self.api_key), key_source)

    def complete(self, messages: list[dict], **kwargs) -> str:
        """Return the model's reply text for a chat ``messages`` list."""
        raise NotImplementedError

    def stream(self, messages: list[dict], **kwargs):
        """Yield reply text chunks. Default: one chunk from complete()."""
        yield self.complete(messages, **kwargs)

    def test_key(self) -> tuple[bool, str]:
        """Cheap call that proves the key works. Returns (ok, message)."""
        try:
            reply = self.complete(
                [{"role": "user", "content": "Reply with the single word OK."}],
                max_tokens=5,
            )
            return ("OK" in reply.upper(), redact(reply.strip()[:80]) or "no reply")
        except ProviderError as exc:
            return False, str(exc)

    # -- shared HTTP helper -------------------------------------------------
    def _post(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        try:
            resp = requests.post(url, json=payload, headers=headers or {},
                                 timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise ProviderError(f"Network error talking to {self.name}: "
                                f"{redact(str(exc))}") from exc
        if resp.status_code >= 400:
            raise ProviderError(
                f"{self.name} API error {resp.status_code}: "
                f"{redact(resp.text[:300])}")
        try:
            return resp.json()
        except json.JSONDecodeError as exc:
            raise ProviderError(f"{self.name} returned bad JSON") from exc


class GeminiProvider(LLMProvider):
    name = "gemini"

    def complete(self, messages: list[dict], **kwargs) -> str:
        if not self.api_key:
            raise ProviderError("No Gemini API key set")
        contents = [
            {"role": "user" if m["role"] == "user" else "model",
             "parts": [{"text": m["content"]}]}
            for m in messages if m["role"] in ("user", "assistant")
        ]
        data = self._post(
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}",
            {"contents": contents,
             "generationConfig": {"maxOutputTokens": kwargs.get("max_tokens", 512),
                                  "temperature": 0.3}},
        )
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"Gemini reply had no text: {redact(str(data)[:200])}") from exc


class OpenAIProvider(LLMProvider):
    name = "openai"

    def complete(self, messages: list[dict], **kwargs) -> str:
        if not self.api_key:
            raise ProviderError("No OpenAI API key set")
        data = self._post(
            "https://api.openai.com/v1/chat/completions",
            {"model": self.model, "messages": messages,
             "max_tokens": kwargs.get("max_tokens", 512), "temperature": 0.3},
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"OpenAI reply had no text: {redact(str(data)[:200])}") from exc


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def complete(self, messages: list[dict], **kwargs) -> str:
        if not self.api_key:
            raise ProviderError("No Anthropic API key set")
        system = ""
        msgs = []
        for m in messages:
            if m["role"] == "system":
                system = m["content"]
            else:
                msgs.append({"role": m["role"], "content": m["content"]})
        data = self._post(
            "https://api.anthropic.com/v1/messages",
            {"model": self.model, "max_tokens": kwargs.get("max_tokens", 512),
             "system": system, "messages": msgs},
            headers={"x-api-key": self.api_key,
                     "anthropic-version": "2023-06-01"},
        )
        try:
            return "".join(b.get("text", "") for b in data["content"])
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"Anthropic reply had no text: {redact(str(data)[:200])}") from exc


class MockProvider(LLMProvider):
    """Offline stand-in used by tests and the demo run. No network, no key."""

    name = "mock"

    def __init__(self, api_key: str = "", model: str = "mock"):
        super().__init__(api_key, model)
        self.replies: list[str] = []
        self.calls: list[list[dict]] = []

    def complete(self, messages: list[dict], **kwargs) -> str:
        self.calls.append(messages)
        if self.replies:
            return self.replies.pop(0)
        last = messages[-1]["content"] if messages else ""
        return (f"Mock answer to: {last[:120]} — keep it short, confident, "
                "and specific to the question asked.")


PROVIDERS: dict[str, type[LLMProvider]] = {
    "gemini": GeminiProvider,
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "mock": MockProvider,
}


def make_provider(name: str, api_key: str, model: str = "") -> LLMProvider:
    """Build a provider by name. Unknown names raise ValueError."""
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"Unknown provider {name!r}; "
                         f"choose from {sorted(PROVIDERS)}")
    return cls(api_key, model or DEFAULT_MODELS.get(name, ""))


def available_models(settings) -> list[tuple[str, str]]:
    """(provider, model) pairs the user can actually pick this session.

    Only providers with a key present are listed, plus the offline mock —
    a model the user cannot pay for (no key) never shows up.
    """
    from .config import ENV_KEYS  # local import: avoid a cycle at module load
    import os
    out: list[tuple[str, str]] = []
    for name in ("gemini", "openai", "anthropic"):
        key = os.environ.get(ENV_KEYS.get(name, ""), "") or \
            settings.api_keys.get(name, "")
        if key:
            out.append((name, settings.model_for(name)))
    out.append(("mock", "mock"))
    return out
