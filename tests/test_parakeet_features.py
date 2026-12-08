"""Tests for the Parakeet-style behaviours: speakers, resume/JD context,
per-session model picker, Auto Answer, coding answers, languages,
transcript toggle, and the mock interview / question bank."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.answer import AnswerEngine, build_messages  # noqa: E402
from interview_copilot.app import Copilot  # noqa: E402
from interview_copilot.config import (  # noqa: E402
    LANGUAGE_NAMES, Settings, WHISPER_LANGUAGES,
)
from interview_copilot.context import (  # noqa: E402
    build_context_block, load_resume_file,
)
from interview_copilot.prep import (  # noqa: E402
    CATEGORIES, MockInterview, all_questions, list_categories,
    questions_for,
)
from interview_copilot.providers import MockProvider, available_models  # noqa: E402
from interview_copilot.session_log import SessionLog  # noqa: E402
from interview_copilot.transcriber import (  # noqa: E402
    TranscriptBuffer, TranscriptSegment,
)


def _copilot(**overrides):
    settings = Settings(provider="mock", **overrides)
    provider = MockProvider()
    copilot = Copilot(settings=settings, provider=provider)
    copilot.engine = AnswerEngine(
        provider, style="concise",
        resume_text=settings.resume_text,
        job_description=settings.job_description,
        language=settings.language)
    return copilot, provider


# -- question bank -----------------------------------------------------------

def test_question_bank_has_categories_and_questions():
    assert set(CATEGORIES) >= {"behavioural", "technical_python",
                               "system_design"}
    assert len(questions_for("behavioural")) >= 5
    assert len(questions_for("technical_python")) >= 5
    assert len(questions_for("system_design")) >= 4
    assert len(all_questions()) >= 20
    assert "startup" in list_categories()
    for cat, q in all_questions():
        assert q.strip().endswith(("?", "."))


def test_mock_interview_flow_with_mocked_llm():
    mock = MockProvider()
    mock.replies = ['{"well_answered": ["Tell me about yourself."], '
                    '"thin": ["What is a generator?"], '
                    '"tips": ["Add one concrete example."]}']
    interview = MockInterview(provider=mock, count=2, seed=7)
    q1 = interview.next_question()
    assert q1
    interview.submit_answer(
        "I am a Python developer with five years of experience building "
        "APIs, and I once cut latency by 40 percent by adding caching.")
    q2 = interview.next_question()
    assert q2 and q2 != q1
    interview.submit_answer("A generator yields values lazily.")
    assert interview.next_question() is None
    review = interview.finish()
    assert review["method"] == "llm"
    assert review["thin"] == ["What is a generator?"]
    assert review["tips"]


def test_mock_interview_heuristic_review_without_llm():
    interview = MockInterview(provider=None, count=2, seed=3)
    interview.next_question()
    interview.submit_answer(
        "I led a team of four engineers and shipped a payment service "
        "that handled ten thousand requests a day, because we needed it.")
    interview.next_question()
    interview.submit_answer("Yes.")
    review = interview.finish()
    assert review["method"] == "heuristic"
    assert len(review["thin"]) == 1
    assert len(review["well_answered"]) == 1


# -- resume / JD context ------------------------------------------------------

def test_resume_and_jd_ground_the_prompt():
    messages = build_messages(
        "Tell me about yourself", [], "concise",
        resume_text="Shakhar Deb — Python developer, built ClingoHub",
        job_description="Python Backend Developer at a fintech startup",
        language="en")
    system = messages[0]["content"]
    assert "ClingoHub" in system
    assert "fintech startup" in system
    assert "never invent" in system


def test_resume_file_loading_txt_and_missing(tmp_path):
    resume = tmp_path / "resume.txt"
    resume.write_text("Jane Doe — Python dev, 5 years", encoding="utf-8")
    text, error = load_resume_file(resume)
    assert error == "" and "Jane Doe" in text
    _, error = load_resume_file(tmp_path / "nope.txt")
    assert "not found" in error
    _, error = load_resume_file(tmp_path / "resume.pdf")
    assert "not found" in error


def test_context_block_empty_without_inputs():
    assert build_context_block() == ""
    assert "CANDIDATE RESUME" in build_context_block("my resume", "")


# -- per-session model picker -------------------------------------------------

def test_available_models_only_lists_keyed_providers(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = Settings(api_keys={"openai": "file-key"})
    models = available_models(settings)
    assert ("openai", settings.model_for("openai")) in models
    assert ("mock", "mock") in models
    assert all(p != "gemini" for p, _ in models)


def test_session_model_override_picks_provider():
    settings = Settings(provider="gemini", session_provider="mock",
                        session_model="mock")
    copilot = Copilot(settings=settings)
    assert copilot.provider.name == "mock"


# -- Auto Answer ---------------------------------------------------------------

def test_auto_answer_off_holds_question_pending(tmp_path):
    copilot, provider = _copilot(auto_answer=False)
    copilot.session_log = SessionLog(directory=tmp_path)
    result = copilot.handle_question("What is your experience with Python?")
    assert result.get("pending") is True
    assert len(provider.calls) == 0, "no LLM call until Answer is pressed"
    assert "Auto Answer OFF" in copilot.overlay_state.status
    entry = copilot.answer_pending()
    assert "error" not in entry
    assert len(provider.calls) == 1
    assert copilot.pending_question is None


def test_auto_answer_on_answers_immediately(tmp_path):
    copilot, provider = _copilot(auto_answer=True)
    copilot.session_log = SessionLog(directory=tmp_path)
    entry = copilot.handle_question("What is your experience with Python?")
    assert "error" not in entry and not entry.get("pending")
    assert len(provider.calls) == 1


def test_answer_pending_without_question_errors():
    copilot, _ = _copilot(auto_answer=False)
    assert "error" in copilot.answer_pending()


def test_answer_with_screenshot_reports_ocr_unavailable():
    copilot, provider = _copilot()
    result = copilot.answer_with_screenshot("Write a function to sort a list")
    assert "error" in result
    assert "OCR unavailable" in result["error"]
    assert len(provider.calls) == 0


# -- coding answers ------------------------------------------------------------

def test_coding_prompt_asks_for_breakdown():
    messages = build_messages(
        "Write a function to reverse a linked list", [], "concise")
    system = messages[0]["content"]
    assert "Approach" in system
    assert "complexity" in system.lower()
    assert "Edge cases" in system


def test_coding_answer_flags_missing_sections():
    from interview_copilot.answer import format_answer
    out = format_answer("Use two pointers and swap the links.",
                        "Write a function to reverse a linked list")
    assert "Approach" in out or "Complexity" in out
    assert "Edge cases" in out


# -- speakers + transcript toggle ------------------------------------------------

def test_speaker_labels_in_transcript():
    buffer = TranscriptBuffer()
    buffer.add([TranscriptSegment("Tell me about yourself", 0, 1)],
               speaker="Interviewer")
    buffer.add([TranscriptSegment("I am a Python developer", 1, 2)],
               speaker="You")
    labelled = buffer.labelled_text()
    assert "Interviewer: Tell me about yourself" in labelled
    assert "You: I am a Python developer" in labelled


def test_pipeline_logs_speaker(tmp_path):
    copilot, _ = _copilot()
    copilot.session_log = SessionLog(directory=tmp_path)
    entry = copilot.handle_question("What is your experience with Python?",
                                    speaker="Interviewer")
    assert entry["speaker"] == "Interviewer"
    assert "Interviewer" in copilot.overlay_state.status


def test_transcript_toggle_off_writes_nothing(tmp_path):
    log = SessionLog(directory=tmp_path, enabled=False)
    entry = log.add("What is your experience?", "An answer", "mock", "mock")
    assert entry["saved"] is False
    assert log.path is None
    assert log.entries == 0
    assert log.read_all() == []
    assert not list(tmp_path.iterdir())


def test_transcript_toggle_on_writes_file(tmp_path):
    log = SessionLog(directory=tmp_path, enabled=True)
    log.add("What is your experience?", "An answer", "mock", "mock")
    assert log.entries == 1
    assert log.read_all()[0]["saved"] is True


# -- languages -------------------------------------------------------------------

def test_language_list_covers_common_languages():
    codes = [code for code, _ in WHISPER_LANGUAGES]
    assert len(codes) >= 50
    for code in ("en", "hi", "es", "fr", "de", "ja", "zh", "pt", "ar"):
        assert code in codes
    assert LANGUAGE_NAMES["hi"] == "Hindi"


def test_non_english_answers_follow_session_language():
    messages = build_messages("Tell me about yourself", [], "concise",
                              language="hi")
    assert "Hindi" in messages[0]["content"]
    messages_en = build_messages("Tell me about yourself", [], "concise",
                                 language="en")
    assert "Hindi" not in messages_en[0]["content"]


def test_settings_rejects_bad_language():
    settings = Settings.from_dict({"language": "xx"})
    assert settings.language == "en"
