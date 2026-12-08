"""The answer pipeline: question -> prompt -> LLM -> interview-ready answer.

Answers are short on purpose: an interviewer waits seconds, not minutes.
The pipeline classifies the question (behavioural / coding / general) and
formats the reply to match — STAR bullets for behavioural questions, a code
block for coding questions, plain 2–4 sentences otherwise.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .config import LANGUAGE_NAMES
from .context import build_context_block
from .providers import LLMProvider

BEHAVIOURAL_WORDS = {
    "tell me about a time", "describe a time", "give an example",
    "challenge", "conflict", "difficult", "mistake", "failure", "team",
    "leadership", "disagreement", "proud", "weakness", "strength",
}
CODING_WORDS = {
    "code", "function", "algorithm", "implement", "write a", "debug",
    "complexity", "data structure", "sql", "query", "bug", "reverse",
    "sort", "array", "string",
}
# Bare technology names ("Python", "JavaScript") do NOT make a question a
# coding question on their own — "Tell me about your Python experience"
# is a general question, not a request for code. A coding question needs
# a coding action word from CODING_WORDS above.


def classify_question(question: str) -> str:
    """Return 'behavioural', 'coding' or 'general' for a question."""
    text = question.lower()
    if any(word in text for word in BEHAVIOURAL_WORDS):
        return "behavioural"
    if any(word in text for word in CODING_WORDS):
        return "coding"
    return "general"


def build_messages(question: str, history: list[dict],
                   style: str = "concise", resume_text: str = "",
                   job_description: str = "", language: str = "en") -> list[dict]:
    """Build the chat messages sent to the LLM.

    ``history`` is a list of {"question": ..., "answer": ...} dicts; only the
    last 4 turns are included so the prompt stays small and fast. Resume /
    job-description context grounds the answer in the user's real
    background, and the session language is honoured.
    """
    style_rules = {
        "concise": ("Answer in 2-4 short sentences. Be direct and confident. "
                    "No filler, no preamble."),
        "detailed": ("Answer thoroughly in 5-8 sentences, with a concrete "
                     "example where it helps."),
        "code-first": ("Lead with a short code snippet that answers the "
                       "question, then 1-2 sentences explaining it."),
    }
    system = (
        "You are an interview copilot. The user is in a live job interview "
        "and needs a short answer they can say out loud. "
        + style_rules.get(style, style_rules["concise"])
        + " Use first person ('I'). Never mention that you are an AI or "
        "that the user is getting help."
    )
    if language and language != "en":
        system += (f" Answer in {LANGUAGE_NAMES.get(language, language)}.")
    kind = classify_question(question)
    if kind == "coding":
        system += (" Structure coding answers as: 1) Approach in one line, "
                   "2) Pseudocode or code, 3) Time and space complexity, "
                   "4) Edge cases.")
    context = build_context_block(resume_text, job_description)
    if context:
        system += context
    messages = [{"role": "system", "content": system}]
    for turn in history[-4:]:
        messages.append({"role": "user", "content": turn["question"]})
        messages.append({"role": "assistant", "content": turn["answer"]})
    messages.append({"role": "user", "content": question})
    return messages


def format_answer(raw: str, question: str, style: str = "concise") -> str:
    """Tidy a raw LLM reply into the shape the overlay shows.

    Behavioural answers get a short STAR outline appended when the model
    did not already give bullets; coding answers keep their code block.
    """
    text = (raw or "").strip()
    if not text:
        return "No answer came back — try asking again."
    kind = classify_question(question)
    if kind == "behavioural" and "•" not in text and "-" not in text.split("\n")[0]:
        text += ("\n\n• Situation: set the scene in one line\n"
                 "• Task: what you had to do\n"
                 "• Action: what you actually did\n"
                 "• Result: the outcome, with a number if you have one")
    if kind == "coding":
        lowered = text.lower()
        missing = [label for label, keys in
                   (("Approach", ("approach",)),
                    ("Complexity", ("complexity", "o(n", "o(1")),
                    ("Edge cases", ("edge case",)))
                   if not any(k in lowered for k in keys)]
        if missing:
            text += ("\n\n(Structure to cover when you say it: "
                     + ", ".join(missing) + ".)")
    # Keep the overlay readable: cap very long replies.
    if len(text) > 1200 and style == "concise":
        text = text[:1200].rsplit(" ", 1)[0] + "…"
    return text


@dataclass
class AnswerResult:
    question: str
    answer: str
    kind: str
    provider: str
    model: str
    latency_ms: int
    error: str = ""


@dataclass
class AnswerEngine:
    """Runs the full pipeline: classify -> prompt -> LLM -> format."""

    provider: LLMProvider
    style: str = "concise"
    history: list[dict] = field(default_factory=list)
    resume_text: str = ""
    job_description: str = ""
    language: str = "en"

    def answer(self, question: str) -> AnswerResult:
        question = (question or "").strip()
        if not question:
            return AnswerResult(question, "", "general",
                                self.provider.name, self.provider.model, 0,
                                "Empty question")
        kind = classify_question(question)
        started = time.monotonic()
        try:
            messages = build_messages(question, self.history, self.style,
                                      self.resume_text, self.job_description,
                                      self.language)
            raw = self.provider.complete(messages)
            latency = int((time.monotonic() - started) * 1000)
            formatted = format_answer(raw, question, self.style)
            self.history.append({"question": question, "answer": formatted})
            return AnswerResult(question, formatted, kind,
                                self.provider.name, self.provider.model, latency)
        except Exception as exc:  # noqa: BLE001 - surfaced in the result
            latency = int((time.monotonic() - started) * 1000)
            return AnswerResult(question, "", kind, self.provider.name,
                                self.provider.model, latency, str(exc))

    def clear_history(self) -> None:
        self.history.clear()
