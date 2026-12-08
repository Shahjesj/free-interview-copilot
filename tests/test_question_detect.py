"""Tests for question vs non-question analysis and the pipeline skip."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.answer import AnswerEngine  # noqa: E402
from interview_copilot.app import Copilot  # noqa: E402
from interview_copilot.config import Settings  # noqa: E402
from interview_copilot.providers import MockProvider  # noqa: E402
from interview_copilot.question_detect import (  # noqa: E402
    classify_local, classify_utterance,
)
from interview_copilot.session_log import SessionLog  # noqa: E402


def _copilot(**overrides):
    settings = Settings(provider="mock", **overrides)
    provider = MockProvider()
    copilot = Copilot(settings=settings, provider=provider)
    copilot.engine = AnswerEngine(provider, style="concise")
    copilot.session_log = SessionLog(directory=Path("/tmp"))
    return copilot, provider


# -- clear questions: heuristic only, no LLM call --------------------------

def test_wh_question_detected_without_llm():
    mock = MockProvider()
    result = classify_utterance("What is your experience with Python?", mock)
    assert result.is_question and result.label == "QUESTION"
    assert result.confidence >= 0.8
    assert result.llm_used is False and len(mock.calls) == 0


def test_yes_no_question_detected_without_llm():
    mock = MockProvider()
    result = classify_utterance("Can you work weekends?", mock)
    assert result.is_question
    assert len(mock.calls) == 0


def test_tell_me_about_counts_as_question():
    result = classify_local("Tell me about yourself")
    assert result.is_question
    assert "tell me about" in result.reason


def test_walk_me_through_and_describe_a_time_are_questions():
    assert classify_local("Walk me through your last project").is_question
    assert classify_local(
        "Describe a time you handled a difficult client").is_question


def test_fragment_with_question_mark_goes_to_llm():
    mock = MockProvider()
    mock.replies = ['{"is_question": true, "confidence": 0.9, '
                    '"reason": "asks for information"}']
    result = classify_utterance("And your Python experience?", mock)
    assert result.is_question
    assert result.llm_used is True and result.method == "heuristic+llm"
    assert len(mock.calls) == 1


# -- clear non-questions: heuristic only, no LLM call ----------------------

def test_statement_is_not_a_question():
    mock = MockProvider()
    result = classify_utterance("Our team is based in London", mock)
    assert not result.is_question
    assert len(mock.calls) == 0


def test_filler_and_small_talk_are_not_questions():
    for text in ("Okay", "Thanks, that was great", "Let me think about that",
                 "We'll be in touch", "Great, thanks for coming in"):
        result = classify_local(text)
        assert not result.is_question, text
        assert result.confidence >= 0.9, text


def test_interviewer_statement_about_the_company():
    result = classify_local("I have five years of Python experience")
    assert not result.is_question


# -- ambiguous cases: LLM path ----------------------------------------------

def test_ambiguous_case_follows_llm_no_verdict():
    mock = MockProvider()
    mock.replies = ['{"is_question": false, "confidence": 0.85, '
                    '"reason": "statement, no request"}']
    result = classify_utterance("How do you handle tight deadlines", mock)
    assert not result.is_question
    assert result.llm_used is True


def test_llm_garbage_reply_falls_back_to_heuristic():
    mock = MockProvider()
    mock.replies = ["not json at all"]
    result = classify_utterance("And your Python experience?", mock)
    assert result.method == "heuristic"
    assert result.llm_used is False
    assert result.is_question  # trailing "?" still wins the fallback


def test_strictness_changes_whether_llm_is_called():
    text = "And your Python experience?"
    strict_mock = MockProvider()
    classify_utterance(text, strict_mock, "strict")
    assert len(strict_mock.calls) == 1, "strict should ask the LLM"
    lenient_mock = MockProvider()
    result = classify_utterance(text, lenient_mock, "lenient")
    assert len(lenient_mock.calls) == 0, "lenient should decide locally"
    assert result.is_question


# -- pipeline: skip behaviour ------------------------------------------------

def test_pipeline_skips_non_question_without_llm_call(tmp_path):
    copilot, provider = _copilot()
    copilot.session_log = SessionLog(directory=tmp_path)
    entry = copilot.handle_question("Thanks, that was really great")
    assert entry["skipped"] is True
    assert entry["classification"] == "NOT_QUESTION"
    assert len(provider.calls) == 0, "no LLM call for a non-question"
    assert "Not a question" in copilot.overlay_state.answer
    assert "Skipped" in copilot.overlay_state.status


def test_pipeline_answers_question_and_logs_classification(tmp_path):
    copilot, provider = _copilot()
    copilot.session_log = SessionLog(directory=tmp_path)
    entry = copilot.handle_question("What is your experience with Python?")
    assert "error" not in entry and entry.get("skipped") is not True
    assert entry["classification"] == "QUESTION"
    assert entry["confidence"] >= 0.6
    assert len(provider.calls) == 1
    assert "Question (confidence" in copilot.overlay_state.status


def test_pipeline_toggle_off_answers_non_questions(tmp_path):
    copilot, provider = _copilot(answer_only_questions=False)
    copilot.session_log = SessionLog(directory=tmp_path)
    entry = copilot.handle_question("Thanks, that was really great")
    assert entry.get("skipped") is not True
    assert len(provider.calls) == 1, "toggle off means answer everything"
    assert entry["classification"] == "NOT_QUESTION"


def test_settings_toggle_and_strictness_persist(tmp_path):
    from interview_copilot.config import load_settings, save_settings
    path = tmp_path / "settings.json"
    settings = Settings(answer_only_questions=False,
                        question_strictness="strict")
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded.answer_only_questions is False
    assert loaded.question_strictness == "strict"
    bad = Settings.from_dict({"question_strictness": "wild",
                              "answer_only_questions": "yes"})
    assert bad.question_strictness == "balanced"
    assert bad.answer_only_questions is True


def test_skipped_entries_read_back_from_log(tmp_path):
    copilot, provider = _copilot()
    copilot.session_log = SessionLog(directory=tmp_path)
    copilot.handle_question("What is your experience with Python?")
    copilot.handle_question("Okay")
    rows = copilot.session_log.read_all()
    assert len(rows) == 2
    assert rows[0]["classification"] == "QUESTION"
    assert rows[0]["skipped"] is False
    assert rows[1]["classification"] == "NOT_QUESTION"
    assert rows[1]["skipped"] is True
