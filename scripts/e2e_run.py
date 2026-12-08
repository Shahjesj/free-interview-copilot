"""End-to-end verification run (headless, offscreen).

1. Transcribes a real spoken WAV with faster-whisper (tiny model, local).
2. Answers a real interview question through the mocked LLM path.
3. Renders the PyQt6 overlay offscreen and saves a screenshot.

Run:  QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/e2e_run.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.answer import AnswerEngine  # noqa: E402
from interview_copilot.app import Copilot  # noqa: E402
from interview_copilot.config import Settings  # noqa: E402
from interview_copilot.overlay import create_overlay_window  # noqa: E402
from interview_copilot.providers import MockProvider  # noqa: E402
from interview_copilot.transcriber import WhisperTranscriber  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = Path.home() / "workspace/job-projects/local-voice-studio/samples/tts-sample.wav"


def main() -> int:
    print("== 1. Real transcription (faster-whisper tiny, local) ==")
    transcriber = WhisperTranscriber(model_size="tiny", language="en")
    transcript = transcriber.transcribe_file(SAMPLE)
    print(f"TRANSCRIPT: {transcript}")
    assert "Voice Studio" in transcript or "Local" in transcript, \
        "transcription did not recognise the sample speech"

    print("\n== 2. Answer pipeline (mocked LLM) ==")
    settings = Settings(provider="mock")
    copilot = Copilot(settings=settings, provider=MockProvider())
    copilot.engine = AnswerEngine(MockProvider(), style="concise")
    question = "Tell me about yourself and your experience with Python"
    entry = copilot.handle_question(question)
    assert "error" not in entry, entry
    print(f"Q: {entry['question']}")
    print(f"A: {entry['answer']}")
    print(f"logged to: {copilot.session_log.path}")

    print("\n== 3. Overlay screenshot (offscreen Qt) ==")
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    window = create_overlay_window(copilot.overlay_state)
    window.show()
    app.processEvents()
    shot = window.grab()
    out = ROOT / "docs" / "screenshot-overlay.png"
    out.parent.mkdir(exist_ok=True)
    shot.save(str(out))
    print(f"screenshot saved: {out} ({shot.width()}x{shot.height()})")
    print(f"overlay shows Q: {copilot.overlay_state.question[:60]}")
    print(f"overlay shows A: {copilot.overlay_state.answer[:60]}")
    print("\nE2E OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
