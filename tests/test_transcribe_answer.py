"""Tests for transcription chunking, dedupe, and the answer pipeline."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.answer import (  # noqa: E402
    AnswerEngine, build_messages, classify_question, format_answer,
)
from interview_copilot.providers import MockProvider  # noqa: E402
from interview_copilot.transcriber import (  # noqa: E402
    TranscriptBuffer, TranscriptSegment, chunk_audio, dedupe_text,
)


def test_chunk_audio_splits_at_max_length():
    audio = np.ones(16000 * 9, dtype=np.float32) * 0.5  # 9 loud seconds
    chunks = chunk_audio(audio, chunk_seconds=4.0)
    assert len(chunks) == 3
    assert sum(len(c) for c in chunks) == len(audio)


def test_chunk_audio_cuts_early_on_silence():
    loud = np.ones(16000, dtype=np.float32) * 0.5
    quiet = np.zeros(16000, dtype=np.float32)
    chunks = chunk_audio(np.concatenate([loud, quiet, loud]), chunk_seconds=10.0)
    # first chunk ends after the silence, rest is a second chunk
    assert len(chunks) == 2
    assert len(chunks[0]) < 16000 * 3


def test_chunk_audio_empty():
    assert chunk_audio(np.empty(0, dtype=np.float32)) == []


def test_dedupe_removes_overlap():
    prev = "tell me about yourself and your background"
    new = "your background in python and data"
    assert dedupe_text(prev, new) == "in python and data"


def test_dedupe_no_overlap_unchanged():
    assert dedupe_text("hello world", "something else") == "something else"


def test_transcript_buffer_merges_without_repeats():
    buf = TranscriptBuffer()
    buf.add([TranscriptSegment("tell me about yourself")])
    buf.add([TranscriptSegment("yourself and your experience")])
    assert buf.text == "tell me about yourself and your experience"


def test_classify_question_types():
    assert classify_question("Tell me about a time you led a team") == "behavioural"
    assert classify_question("Write a function to reverse a string") == "coding"
    assert classify_question("Why do you want this job?") == "general"


def test_build_messages_keeps_last_four_turns():
    history = [{"question": f"q{i}", "answer": f"a{i}"} for i in range(6)]
    messages = build_messages("new question", history)
    # system + 4 turns * 2 + final question = 10
    assert len(messages) == 10
    assert messages[0]["role"] == "system"
    assert messages[-1]["content"] == "new question"


def test_answer_engine_uses_mock_and_formats():
    mock = MockProvider()
    mock.replies = ["I led a team of four and shipped the project two weeks early."]
    engine = AnswerEngine(mock, style="concise")
    result = engine.answer("Tell me about a time you led a team")
    assert result.kind == "behavioural"
    assert "Situation:" in result.answer  # STAR outline appended
    assert result.error == ""
    assert result.latency_ms >= 0
    assert len(engine.history) == 1


def test_answer_engine_empty_question_errors():
    engine = AnswerEngine(MockProvider())
    result = engine.answer("   ")
    assert result.error == "Empty question"


def test_answer_engine_provider_failure_surfaced():
    class Broken(MockProvider):
        def complete(self, messages, **kwargs):
            raise RuntimeError("boom")
    engine = AnswerEngine(Broken())
    result = engine.answer("Why this job?")
    assert result.error == "boom"
    assert result.answer == ""


def test_format_answer_empty_raw():
    assert "try asking again" in format_answer("", "hello?")
