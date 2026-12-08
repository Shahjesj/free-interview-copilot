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
from .question_detect import Classification, QuestionDetector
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
    detector: QuestionDetector | None = None

    def __post_init__(self):
        # Per-session model picker: a session override wins over the
        # default provider; only providers with a key can be picked.
        provider_name = self.settings.session_provider or self.settings.provider
        if self.provider is None:
            self.provider = make_provider(
                provider_name, self.settings.api_key_for(provider_name),
                self.settings.session_model
                or self.settings.model_for(provider_name))
        if self.transcriber is None:
            self.transcriber = WhisperTranscriber(
                model_size=self.settings.whisper_model,
                language=self.settings.language)
        if self.engine is None:
            self.engine = AnswerEngine(
                self.provider, self.settings.answer_style,
                resume_text=self.settings.resume_text,
                job_description=self.settings.job_description,
                language=self.settings.language)
        if self.session_log is None:
            self.session_log = SessionLog(
                enabled=self.settings.save_transcripts)
        if self.detector is None:
            self.detector = QuestionDetector(
                provider=self.provider,
                strictness=self.settings.question_strictness)
        self.pending_question: str | None = None
        self.pending_verdict: Classification | None = None
        self.last_speaker: str = ""
        self.buffer = TranscriptBuffer()
        self.recorder = MicRecorder(device=self.settings.mic_device)
        # System-audio / loopback recorder: hears the interviewer. Only
        # created when the user picked a loopback device — without one,
        # everything heard is the mic, i.e. "You".
        self.loopback_recorder = (
            MicRecorder(device=self.settings.loopback_device)
            if self.settings.loopback_device is not None else None)
        self._listen_thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- utterance -> classify -> answer or skip (the part the overlay
    #    and tests both use) ------------------------------------------------
    def classify(self, utterance: str) -> Classification:
        """Classify one utterance. When the toggle is off, the heuristic
        verdict is still computed for the log, but no LLM check is spent."""
        if self.settings.answer_only_questions:
            return self.detector.classify(utterance)
        from .question_detect import classify_local
        return classify_local(utterance,
                              self.settings.question_strictness)

    def handle_question(self, question: str, speaker: str = "Interviewer") -> dict:
        """Handle one heard utterance: classify it, answer it only if it
        is a question (or the toggle is off), show the verdict in the
        overlay, and log everything. Returns the log entry.

        ``speaker`` is "Interviewer" for system-audio / loopback input and
        "You" for the microphone. With Auto Answer off, a detected
        question is held as pending until answer_pending() is called.
        """
        question = (question or "").strip()
        if not question:
            return {"error": "Empty question"}
        self.last_speaker = speaker
        verdict = self.classify(question)
        if self.settings.answer_only_questions and not verdict.is_question:
            note = (f"Not a question — skipped: {verdict.reason} "
                    f"(confidence {int(verdict.confidence * 100)}%)")
            self.overlay_state.set_qa(question, note)
            self.overlay_state.status = (
                f"{speaker} • Skipped — not a question "
                f"(confidence {int(verdict.confidence * 100)}%, "
                f"{verdict.method})")
            return self.session_log.add(
                question, note, "", "", 0, "",
                classification=verdict.label,
                confidence=verdict.confidence, skipped=True,
                speaker=speaker)
        if not self.settings.auto_answer:
            self.pending_question = question
            self.pending_verdict = verdict
            self.overlay_state.set_qa(
                question, "Question detected — press Answer (Ctrl+Shift+A).")
            self.overlay_state.status = (
                f"{speaker} • Question (confidence "
                f"{int(verdict.confidence * 100)}%) — Auto Answer OFF, "
                f"waiting for you")
            return {"pending": True, "question": question,
                    "classification": verdict.label,
                    "confidence": verdict.confidence}
        return self._answer_now(question, verdict, speaker)

    def answer_pending(self) -> dict:
        """Answer the held question (manual Answer / Ctrl+Shift+A)."""
        if not self.pending_question or self.pending_verdict is None:
            return {"error": "No pending question"}
        question, verdict = self.pending_question, self.pending_verdict
        self.pending_question = None
        self.pending_verdict = None
        return self._answer_now(question, verdict, self.last_speaker)

    def answer_with_screenshot(self, question: str = "") -> dict:
        """Answer a coding question shown on screen (OCR).

        Captures the screen, reads the problem text, and answers it with
        the coding breakdown (approach, pseudocode, complexity, edge
        cases). When OCR is unavailable the error is returned and no LLM
        call is made.
        """
        from .hotkeys import screenshot_question_text
        screen_text, error = screenshot_question_text()
        if error:
            return {"error": error}
        question = (question or self.pending_question or "").strip()
        if not question:
            question = "Explain or solve what is shown on screen."
        combined = f"On screen:\n{screen_text}\n\nQuestion: {question}"
        self.pending_question = None
        self.pending_verdict = None
        # Classify the question itself, not the screen dump around it.
        verdict = self.classify(question)
        if self.settings.answer_only_questions and not verdict.is_question:
            return {"error": f"Screen text is not a question: {verdict.reason}"}
        return self._answer_now(combined, verdict, self.last_speaker)

    def _answer_now(self, question: str, verdict: Classification,
                    speaker: str) -> dict:
        self.overlay_state.set_qa(question, "Thinking…")
        result = self.engine.answer(question)
        if result.error:
            self.overlay_state.set_qa(question, f"Error: {result.error}")
            self.overlay_state.status = f"LLM error — {result.error[:80]}"
            return {"error": result.error}
        self.overlay_state.set_qa(question, result.answer)
        self.overlay_state.status = (
            f"{speaker} • Question (confidence "
            f"{int(verdict.confidence * 100)}%) — "
            f"Answered in {result.latency_ms} ms via "
            f"{result.provider} ({result.model})")
        entry = self.session_log.add(
            question, result.answer, result.provider, result.model,
            result.latency_ms, result.kind,
            classification=verdict.label, confidence=verdict.confidence,
            speaker=speaker)
        return entry

    def handle_audio(self, samples: np.ndarray,
                     speaker: str = "You") -> list[str]:
        """Transcribe audio chunks and handle any new utterance found.

        ``speaker`` labels the audio source: "You" for the microphone,
        "Interviewer" for the system-audio / loopback device. Every
        completed utterance goes through classification; only questions
        are answered. Returns the list of questions answered from this
        audio.
        """
        answered = []
        for chunk in chunk_audio(samples):
            segments = self.transcriber.transcribe_chunk(chunk)
            text = self.buffer.add(segments, speaker=speaker)
            if text and len(text.split()) >= MIN_QUESTION_WORDS:
                utterance = self._extract_question(text)
                if utterance:
                    entry = self.handle_question(utterance, speaker=speaker)
                    if "error" not in entry and not entry.get("skipped"):
                        answered.append(utterance)
                    self.buffer.clear()
        return answered

    def labelled_transcript(self) -> str:
        """The running transcript with 'Interviewer:' / 'You:' labels."""
        return self.buffer.labelled_text()

    @staticmethod
    def _looks_like_question(text: str) -> bool:
        """Backwards-compatible heuristic gate (kept for callers that used
        it). New code should use the QuestionDetector instead."""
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
        loopback_on = False
        if self.loopback_recorder is not None:
            loopback_on = self.loopback_recorder.start()
            if not loopback_on:
                self.overlay_state.status = (
                    "Mic on; loopback failed "
                    f"({self.loopback_recorder.error or 'unknown'}) — "
                    "interviewer audio not captured")
        self.overlay_state.listening = True
        if loopback_on:
            self.overlay_state.status = (
                "Listening… mic = You, system audio = Interviewer")
        elif self.loopback_recorder is None:
            self.overlay_state.status = (
                "Listening (mic only — interviewer audio not captured; "
                "all speech is labelled You)")
        self._stop.clear()
        self._listen_thread = threading.Thread(
            target=self._listen_loop, daemon=True)
        self._listen_thread.start()
        return True

    def _listen_loop(self):
        while not self._stop.is_set():
            time.sleep(0.5)
            try:
                samples = self.recorder.drain()
                if samples.size:
                    self.handle_audio(samples, speaker="You")
                if self.loopback_recorder is not None:
                    loop_samples = self.loopback_recorder.drain()
                    if loop_samples.size:
                        self.handle_audio(loop_samples,
                                          speaker="Interviewer")
            except Exception as exc:  # noqa: BLE001 - keep listening
                self.overlay_state.status = f"Transcription error: {exc}"

    def stop_listening(self):
        self._stop.set()
        self.recorder.stop()
        if self.loopback_recorder is not None:
            self.loopback_recorder.stop()
        self.overlay_state.listening = False
        self.overlay_state.status = "Stopped"

    def apply_settings(self, settings: Settings) -> None:
        """Rebuild provider/engine/detector after the settings dialog."""
        self.settings = settings
        provider_name = settings.session_provider or settings.provider
        self.provider = make_provider(
            provider_name, settings.api_key_for(provider_name),
            settings.session_model or settings.model_for(provider_name))
        self.engine = AnswerEngine(
            self.provider, settings.answer_style,
            resume_text=settings.resume_text,
            job_description=settings.job_description,
            language=settings.language)
        self.detector = QuestionDetector(
            provider=self.provider,
            strictness=settings.question_strictness)
        self.session_log = SessionLog(enabled=settings.save_transcripts)
        self.transcriber = WhisperTranscriber(
            model_size=settings.whisper_model, language=settings.language)

    def clear(self):
        self.buffer.clear()
        self.engine.clear_history()
        self.overlay_state.clear()
        self.pending_question = None
        self.pending_verdict = None
