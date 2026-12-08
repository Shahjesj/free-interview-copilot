"""Entry point: GUI overlay, or headless demo mode for testing.

Usage:
    python run.py                      # full GUI (needs a display + mic)
    python run.py --mock-llm           # GUI with the offline mock provider
    python run.py --demo-question "Tell me about yourself"
                                       # headless: answer one question, print it
    python run.py --transcribe FILE.wav
                                       # headless: transcribe a file, print text
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from interview_copilot.app import Copilot  # noqa: E402
from interview_copilot.config import load_settings, save_settings  # noqa: E402
from interview_copilot.providers import MockProvider  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Free Interview Copilot")
    parser.add_argument("--mock-llm", action="store_true",
                        help="use the offline mock provider (no API key)")
    parser.add_argument("--demo-question", default="",
                        help="headless: answer this question and exit")
    parser.add_argument("--transcribe", default="",
                        help="headless: transcribe this WAV file and exit")
    parser.add_argument("--no-mic", action="store_true",
                        help="do not start microphone listening")
    args = parser.parse_args(argv)

    settings = load_settings()
    copilot = Copilot(settings=settings)
    if args.mock_llm:
        copilot.provider = MockProvider()
        from interview_copilot.answer import AnswerEngine
        copilot.engine = AnswerEngine(copilot.provider, settings.answer_style)

    if args.transcribe:
        from interview_copilot.transcriber import WhisperTranscriber
        transcriber = WhisperTranscriber(model_size=settings.whisper_model,
                                         language=settings.language)
        print("Loading Whisper model…")
        text = transcriber.transcribe_file(args.transcribe)
        print(f"TRANSCRIPT: {text}")
        return 0

    if args.demo_question:
        entry = copilot.handle_question(args.demo_question)
        if "error" in entry:
            print(f"ERROR: {entry['error']}")
            return 1
        print(f"Q: {entry['question']}")
        print(f"A: {entry['answer']}")
        print(f"(provider: {entry['provider']}, {entry['latency_ms']} ms, "
              f"logged to {copilot.session_log.path})")
        return 0

    # -- full GUI ------------------------------------------------------------
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        print("PyQt6 is not installed. Install it with:\n"
              "    pip install -r requirements.txt\n"
              "Or run headless: python run.py --demo-question \"...\"")
        return 1
    from interview_copilot.overlay import (
        create_overlay_window, stealth_supported,
    )
    from interview_copilot.settings_ui import open_settings_dialog

    app = QApplication(sys.argv)
    window = create_overlay_window(copilot.overlay_state)
    window.answer_callback = copilot.answer_pending
    from interview_copilot.hotkeys import HotkeyManager
    hotkeys = HotkeyManager()
    hotkeys.register_defaults(
        lambda: (window.hide() if window.isVisible() else window.show()),
        copilot.answer_pending)
    supported, note = stealth_supported()
    copilot.overlay_state.status = (
        ("Stealth: hidden from screen capture" if supported
         else "Stealth NOT available on this OS — keep the overlay out of "
              "the shared area") + f"  |  {note}")
    window.show()

    # Settings on first run (no key anywhere) — user can cancel and set later.
    if not settings.api_key_for():
        updated = open_settings_dialog(settings, window)
        if updated is not None:
            save_settings(updated)
            copilot.apply_settings(updated)
            settings = updated
    if not args.no_mic:
        copilot.start_listening()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
