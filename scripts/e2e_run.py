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

    print("\n== 4. Question vs non-question analysis (mocked LLM) ==")
    mixed = [
        ("What is your experience with Python?", True),
        ("Tell me about yourself", True),
        ("Can you work weekends?", True),
        ("Thanks, that was really great", False),
        ("Okay", False),
        ("Our team is based in London", False),
    ]
    llm = copilot.engine.provider  # the provider the engine actually calls
    answered = 0
    skipped = 0
    for utterance, is_question in mixed:
        calls_before = len(llm.calls)
        entry = copilot.handle_question(utterance)
        calls_after = len(llm.calls)
        if is_question:
            assert "error" not in entry and not entry.get("skipped"), utterance
            assert entry["classification"] == "QUESTION", utterance
            assert calls_after > calls_before, f"no LLM call for {utterance!r}"
            answered += 1
        else:
            assert entry.get("skipped") is True, utterance
            assert entry["classification"] == "NOT_QUESTION", utterance
            assert calls_after == calls_before, f"LLM called for {utterance!r}"
            assert "Not a question" in copilot.overlay_state.answer, utterance
            skipped += 1
        print(f"  {entry['classification']:12} "
              f"({int(entry['confidence'] * 100)}%) | {utterance}")
    rows = copilot.session_log.read_all()
    logged = [r for r in rows if r["question"] in
              [u for u, _ in mixed]]
    assert len(logged) == len(mixed), "every utterance must be logged"
    assert sum(1 for r in logged if r["skipped"]) == skipped
    print(f"answered {answered}, skipped {skipped}, "
          f"all {len(mixed)} logged with classifications")

    print("\n== 5. Parakeet-style features (mocked LLM) ==")
    from interview_copilot.context import build_context_block  # noqa: E402
    from interview_copilot.prep import MockInterview, questions_for  # noqa: E402
    from interview_copilot.transcriber import (  # noqa: E402
        TranscriptBuffer, TranscriptSegment,
    )

    # Resume + JD context grounds the prompt.
    ctx = build_context_block(
        "Shakhar Deb — Python developer, built ClingoHub",
        "Python Backend Developer at a fintech startup")
    assert "ClingoHub" in ctx and "fintech startup" in ctx
    print("resume + JD context block: OK")

    # Speaker labels in the transcript.
    buf = TranscriptBuffer()
    buf.add([TranscriptSegment("Tell me about yourself", 0, 1)],
            speaker="Interviewer")
    buf.add([TranscriptSegment("I am a Python developer", 1, 2)],
            speaker="You")
    labelled = buf.labelled_text()
    assert "Interviewer: Tell me about yourself" in labelled
    assert "You: I am a Python developer" in labelled
    print("speaker-labelled transcript: OK")

    # Auto Answer off holds the question; manual Answer fires it.
    from interview_copilot.config import Settings as _Settings  # noqa: E402
    from interview_copilot.session_log import SessionLog as _Log  # noqa: E402
    import tempfile  # noqa: E402
    tmp = Path(tempfile.mkdtemp())
    manual_provider = MockProvider()
    manual = Copilot(settings=_Settings(provider="mock", auto_answer=False),
                     provider=manual_provider)
    manual.engine = AnswerEngine(manual_provider, style="concise")
    manual.session_log = _Log(directory=tmp)
    held = manual.handle_question("What is your experience with Python?")
    assert held.get("pending") is True
    assert len(manual.provider.calls) == 0
    done = manual.answer_pending()
    assert "error" not in done and len(manual.provider.calls) == 1
    print("Auto Answer OFF -> pending -> manual Answer: OK")

    # Transcript toggle off writes nothing to disk.
    off_log = _Log(directory=tmp / "off", enabled=False)
    off_log.add("Q?", "A", "mock", "mock")
    assert not (tmp / "off").exists()
    print("transcript toggle OFF writes nothing: OK")

    # Mock interview with the question bank + mocked-LLM review.
    assert len(questions_for("behavioural")) >= 5
    mock_llm = MockProvider()
    mock_llm.replies = ['{"well_answered": ["Tell me about yourself."], '
                        '"thin": [], "tips": ["Keep it up."]}']
    interview = MockInterview(provider=mock_llm, count=1, seed=1)
    q = interview.next_question()
    assert q
    interview.submit_answer(
        "I am a Python developer with five years of experience building "
        "APIs and I once cut latency by 40 percent with caching.")
    assert interview.next_question() is None
    review = interview.finish()
    assert review["method"] == "llm" and review["well_answered"]
    print(f"mock interview + review: OK ({review['method']})")

    print("\nE2E OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
