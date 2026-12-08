"""Question vs non-question analysis.

The copilot should only spend an AI call (and the user's money / latency)
on an actual question. Everything else the mic hears — small talk, filler,
the interviewer talking about the company — is shown in the overlay and
logged, but never sent to the LLM.

Two layers, in order:

1. Fast local heuristics (no network, no cost). Obvious questions and
   obvious non-questions are decided here and the LLM is never called.
2. An optional LLM check, only for utterances whose heuristic score lands
   in the middle band. The check is a tiny JSON prompt to the provider the
   user already configured. If the LLM reply is unusable, the heuristic
   verdict stands.

Strictness only moves the thresholds — it never changes the words checked:

* ``strict``   — needs strong evidence to call something a question
                  (high 0.80, low 0.40): more utterances go to the LLM.
* ``balanced`` — the default (high 0.60, low 0.30).
* ``lenient``  — accepts weaker evidence (high 0.50, low 0.20): fewer
                  LLM checks, more borderline utterances get answered.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

# (high, low) thresholds per strictness level. Score >= high -> QUESTION,
# score <= low -> NOT_QUESTION, anything between -> LLM check.
THRESHOLDS = {
    "strict": (0.80, 0.40),
    "balanced": (0.60, 0.30),
    "lenient": (0.50, 0.20),
}
STRICTNESS_LEVELS = tuple(THRESHOLDS)

_WH_WORDS = ("what", "why", "how", "when", "where", "who", "whom", "whose",
             "which")
_AUXILIARIES = ("can", "could", "would", "should", "is", "are", "was", "were",
                "do", "did", "does", "have", "has", "will", "shall", "may",
                "might", "must")

# In an interview these openers are prompts even without a "?".
# ("tell me about" is a request, not a statement — it expects an answer.)
_QUESTION_PHRASES = (
    "tell me about", "walk me through", "describe a time",
    "give an example", "talk about", "tell us about", "share an example",
    "explain how", "explain why", "tell me a time",
)

# Things people say that are definitely not questions.
_FILLER = (
    "okay", "ok", "great", "thanks", "thank you", "let me think",
    "let me think about that", "hmm", "right", "got it", "sure",
    "we'll be in touch", "we will be in touch", "we'll get back to you",
    "we will get back to you", "nice to meet you", "good to meet you",
    "no worries", "of course", "absolutely",
)

# Openers that usually start a statement, not a question.
_STATEMENT_OPENERS = (
    "i ", "we ", "so ", "the ", "this is", "that is", "my name is",
    "as i said", "in my last role", "our team", "our company",
    "the company", "the role", "the job",
)


@dataclass
class Classification:
    """The verdict for one transcribed utterance."""

    is_question: bool
    confidence: float  # 0.0 - 1.0
    reason: str
    method: str = "heuristic"  # "heuristic", "llm", "heuristic+llm"
    llm_used: bool = False

    @property
    def label(self) -> str:
        return "QUESTION" if self.is_question else "NOT_QUESTION"


def _normalise(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _heuristic_score(text: str) -> tuple[float, str]:
    """Score 0.0-1.0 plus a short reason, from local rules only."""
    lowered = text.lower().strip()
    words = lowered.split()
    score = 0.0
    reasons: list[str] = []

    # Filler / small talk is never a question, however it is phrased.
    for phrase in _FILLER:
        if lowered == phrase or lowered.startswith(phrase + " ") or \
                lowered.startswith(phrase + ","):
            return 0.05, f"filler / small talk ({phrase!r})"
    if len(words) <= 2 and "?" not in text:
        return 0.10, "too short to be a question"

    if text.rstrip().endswith("?"):
        score += 0.45
        reasons.append("ends with '?'")
    elif "?" in text:
        score += 0.15
        reasons.append("contains '?'")

    first = words[0] if words else ""
    if first in _WH_WORDS:
        score += 0.30
        reasons.append(f"starts with wh-word {first!r}")
    elif first in _AUXILIARIES:
        score += 0.30
        reasons.append(f"starts with auxiliary {first!r}")

    for phrase in _QUESTION_PHRASES:
        if lowered.startswith(phrase):
            score += 0.55
            reasons.append(f"interview prompt {phrase!r}")
            break
    else:
        for phrase in _QUESTION_PHRASES:
            if phrase in lowered:
                score += 0.15
                reasons.append(f"contains {phrase!r}")
                break

    if len(words) >= 4:
        score += 0.10
        reasons.append("4+ words")

    for opener in _STATEMENT_OPENERS:
        if lowered.startswith(opener):
            score -= 0.30
            reasons.append(f"statement opener {opener.strip()!r}")
            break

    score = min(1.0, max(0.0, score))
    if score >= 0.60:
        reason = "question signals: " + ", ".join(reasons)
    elif score <= 0.30:
        reason = "looks like a statement: " + ", ".join(reasons) \
            if reasons else "no question signals"
    else:
        reason = "unclear — mixed signals: " + ", ".join(reasons) \
            if reasons else "unclear — no strong signals"
    return score, reason


def classify_local(text: str, strictness: str = "balanced") -> Classification:
    """Heuristic-only verdict. Never calls the LLM."""
    text = _normalise(text)
    if not text:
        return Classification(False, 0.0, "empty utterance")
    strictness = strictness if strictness in THRESHOLDS else "balanced"
    high, low = THRESHOLDS[strictness]
    score, reason = _heuristic_score(text)
    if score >= high:
        return Classification(True, round(score, 2), reason)
    if score <= low:
        return Classification(False, round(1.0 - score, 2), reason)
    return Classification(score >= 0.5, round(score, 2),
                          reason + " (borderline — heuristic only)")


def _llm_check(text: str, provider) -> Classification | None:
    """Ask the configured LLM: is this a question? Returns None if the
    reply cannot be parsed, so the caller falls back to the heuristic."""
    messages = [
        {"role": "system", "content": (
            "You classify utterances heard in a job interview. Reply with "
            "JSON only, no other text: "
            '{"is_question": true or false, "confidence": 0.0-1.0, '
            '"reason": "one short phrase"}. '
            "An utterance is a question if it asks the candidate for "
            "information or an answer - including prompts like 'tell me "
            "about yourself' and fragments ending in '?'. Small talk, "
            "filler, thanks, and statements about the company are not "
            "questions.")},
        {"role": "user", "content": f'Utterance: "{text}"'},
    ]
    try:
        raw = provider.complete(messages, max_tokens=120)
    except Exception:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        is_q = bool(data["is_question"])
        conf = float(data.get("confidence", 0.5))
        reason = str(data.get("reason", "LLM verdict"))[:120]
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    conf = min(1.0, max(0.0, conf))
    return Classification(is_q, round(conf, 2), reason,
                          method="llm", llm_used=True)


def classify_utterance(text: str, provider=None,
                       strictness: str = "balanced") -> Classification:
    """Full verdict: heuristics first, LLM only for the middle band.

    ``provider`` may be None (heuristic only) or any LLMProvider. Obvious
    cases never cost an LLM call.
    """
    text = _normalise(text)
    if not text:
        return Classification(False, 0.0, "empty utterance")
    strictness = strictness if strictness in THRESHOLDS else "balanced"
    high, low = THRESHOLDS[strictness]
    score, reason = _heuristic_score(text)
    if score >= high:
        return Classification(True, round(score, 2), reason)
    if score <= low:
        return Classification(False, round(1.0 - score, 2), reason)
    # Middle band: ask the LLM, fall back to the heuristic if it cannot
    # answer cleanly.
    if provider is not None:
        verdict = _llm_check(text, provider)
        if verdict is not None:
            verdict.method = "heuristic+llm"
            return verdict
        return Classification(score >= 0.5, round(score, 2),
                              reason + " (LLM check failed — heuristic used)",
                              method="heuristic")
    return Classification(score >= 0.5, round(score, 2),
                          reason + " (no provider — heuristic only)")


class QuestionDetector:
    """Stateful wrapper used by the app: one detector per session."""

    def __init__(self, provider=None, strictness: str = "balanced"):
        self.provider = provider
        self.strictness = strictness if strictness in THRESHOLDS else "balanced"

    def classify(self, text: str) -> Classification:
        return classify_utterance(text, self.provider, self.strictness)
