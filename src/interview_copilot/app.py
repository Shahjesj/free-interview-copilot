"""Orchestrator: mic -> chunks -> Whisper -> question -> LLM -> overlay.

The Copilot class owns no Qt code, so the whole loop can run headless in
tests and in the demo run. The GUI (run.py) wires the same class to the
overlay window and the settings dialog.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import numpy as np

from .answer import AnswerEngine
from .audio_capture import MicRecorder
from .config import Settings, load_settings
from .overlay import OverlayState
from .providers import LLMProvider, make_provider
from .session_log import SessionLog
from .transcriber import TranscriptBuffer, WhisperTranscriber, chunk_audio

MIN_QUESTION_WORDS = 3


@dataclass
class Copilot:
    """One interview session: listen, transcribe, answer, log."""

    settings: Settings = field(default_factory=load_settings)
    provider: LLMProvider | None = None
    transcriber: WhisperTranscriber | None = None
    overlay_state: OverlayState = field(default_factory=OverlayState)
    session_log: SessionLog | None = None
    engine: AnswerEngine | None = None

    def __post_init__(self):
        if self.provider is None:
            name = self.settings.provider
            self.provider = make_provider(
                name, self.settings.api_key_for(name),
                self.settings.model_for(name))
        if self.transcriber is None:
            self.transcriber = WhisperTranscriber(
                model_size=self.settings.whisper_model,
                language=self.settings.language)
        if self.engine is None:
            self.engine = AnswerEngine(self.provider, self.settings.answer_style)
        if self.session_log is None:
            self.session_log = SessionLog()
        self.buffer = TranscriptBuffer()
        self.recorder = MicRecorder(device=self.settings.mic_device)
        self._listen_thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- question -> answer (the part the overlay and tests both use) -------
    def handle_question(self, question: str) -> dict:
        """Answer one question: LLM, overlay, log. Returns the log entry."""
        question = (question or "").strip()
        if not question:
            return {"error": "Empty question"}
        self.overlay_state.set_qa(question, "Thinking…")
        result = self.engine.answer(question)
        if result.error:
            self.overlay_state.set_qa(question, f"Error: {result.error}")
            self.overlay_state.status = f"LLM error — {result.error[:80]}"
            return {"error": result.error}
        self.overlay_state.set_qa(question, result.answer)
        self.overlay_state.status = (
            f"Answered in {result.latency_ms} ms via "
            f"{result.provider} ({result.model})")
        entry = self.session_log.add(
            question, result.answer, result.provider, result.model,
            result.latency_ms, result.kind)
        return entry

    def handle_audio(self, samples: np.ndarray) -> list[str]:
        """Transcribe audio chunks and answer any new question found.

        Returns the list of questions answered from this audio.
        """
        answered = []
        for chunk in chunk_audio(samples):
            segments = self.transcriber.transcribe_chunk(chunk)
            text = self.buffer.add(segments)
            if text and self._looks_like_question(text):
                question = self._extract_question(text)
                if question:
                    self.handle_question(question)
                    answered.append(question)
                    self.buffer.clear()
        return answered

    @staticmethod
    def _looks_like_question(text: str) -> bool:
        words = text.split()
        return len(words) >= MIN_QUESTION_WORDS and (
            "?" in text or text.strip().lower().startswith(
                ("tell", "describe", "what", "why", "how", "can you",
                 "could you", "explain", "walk")))

    @staticmethod
    def _extract_question(text: str) -> str:
        """Take the last sentence-ish chunk as the question."""
        text = text.strip()
        if "?" in text:
            return text.rsplit("?", 1)[0].strip() + "?"
        return text

    # -- live listening ------------------------------------------------------
    def start_listening(self) -> bool:
        if not self.recorder.start():
            self.overlay_state.status = self.recorder.error or "Mic failed"
            return False
        self.overlay_state.listening = True
        self.overlay_state.status = "Listening…"
        self._stop.clear()
        self._listen_thread = threading.Thread(
            target=self._listen_loop, daemon=True)
        self._listen_thread.start()
        return True

    def _listen_loop(self):
        while not self._stop.is_set():
            time.sleep(0.5)
            samples = self.recorder.drain()
            if samples.size:
                try:
                    self.handle_audio(samples)
                except Exception as exc:  # noqa: BLE001 - keep listening
                    self.overlay_state.status = f"Transcription error: {exc}"

    def stop_listening(self):
        self._stop.set()
        self.recorder.stop()
        self.overlay_state.listening = False
        self.overlay_state.status = "Stopped"

    def clear(self):
        self.buffer.clear()
        self.engine.clear_history()
        self.overlay_state.clear()
