"""Session log: every Q&A pair is appended to a local JSONL file.

One file per session, named by start time, under
``~/.local/share/free-interview-copilot/sessions/``. Nothing is uploaded
anywhere. API keys are never written here.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .config import APP_NAME, redact


def default_session_dir() -> Path:
    return Path.home() / ".local" / "share" / APP_NAME / "sessions"


@dataclass
class SessionLog:
    directory: Path | None = None
    path: Path | None = None
    entries: int = 0
    enabled: bool = True  # False: keep everything in memory, write nothing

    def __post_init__(self):
        if not self.enabled:
            self.path = None
            return
        directory = self.directory or default_session_dir()
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self.path = directory / f"session-{stamp}.jsonl"

    def add(self, question: str, answer: str, provider: str = "",
            model: str = "", latency_ms: int = 0, kind: str = "",
            classification: str = "", confidence: float | None = None,
            skipped: bool = False, speaker: str = "") -> dict:
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "epoch": time.time(),
            "question": redact(question),
            "answer": redact(answer),
            "provider": provider,
            "model": model,
            "latency_ms": latency_ms,
            "kind": kind,
            "classification": classification,
            "confidence": confidence,
            "skipped": skipped,
            "speaker": speaker,
            "saved": self.enabled,
        }
        if not self.enabled:
            return entry
        with open(self.path, "a", encoding="utf-8") as handle:  # noqa: PTH123
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.entries += 1
        return entry

    def read_all(self) -> list[dict]:
        if not self.enabled or not self.path or not self.path.exists():
            return []
        return [json.loads(line) for line in
                self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
