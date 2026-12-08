"""Prep tools: question bank + mock interview mode.

The question bank is a starter set of real-style interview questions,
grouped by category and by company type. The mock interview draws from it:
an AI interviewer asks the questions one at a time, the user answers out
loud (or types), and afterwards the user gets a short review — which
questions were answered well and which were thin.

Everything runs locally; the review uses the configured LLM when one is
available and a plain length/coverage heuristic otherwise.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field

QUESTION_BANK: dict[str, list[str]] = {
    "behavioural": [
        "Tell me about yourself.",
        "Describe a time you handled a difficult client or stakeholder.",
        "Tell me about a time you failed. What did you learn?",
        "Describe a conflict inside a team and how you resolved it.",
        "Tell me about a time you led a project under a tight deadline.",
        "What is your greatest strength, and give an example?",
        "What is a weakness you are working on?",
        "Why do you want this role, and why now?",
    ],
    "technical_python": [
        "What is the difference between a list and a tuple in Python?",
        "Explain how Python's garbage collection works.",
        "What are decorators, and when would you use one?",
        "How do you handle exceptions in a large Python codebase?",
        "Explain the difference between threading and multiprocessing.",
        "What is a generator, and why is it memory-efficient?",
        "How would you reverse a string in Python without slicing?",
        "Write a function that finds the most frequent element in a list.",
    ],
    "system_design": [
        "Design a URL shortener. Walk me through the components.",
        "How would you design a rate limiter for an API?",
        "Design a chat application for a million users.",
        "How do you scale a database that is getting slow on reads?",
        "Design a notification system for a social app.",
        "How would you handle caching, and where does it go wrong?",
    ],
    "startup": [
        "How do you prioritise when everything is on fire?",
        "Tell me about a time you wore many hats on a small team.",
        "Would you rather ship fast or ship perfect? Why?",
        "How do you work with almost no process or documentation?",
    ],
    "big_tech": [
        "How do you handle ambiguity in a large organisation?",
        "Tell me about a time you influenced a team you did not manage.",
        "How do you balance code quality with delivery speed at scale?",
        "Describe a system you improved that served millions of users.",
    ],
    "finance": [
        "How do you make sure financial data is never wrong?",
        "Tell me about a time you had to be precise under pressure.",
        "How would you explain a technical risk to a non-technical trader?",
        "What would you do if a production bug affected live transactions?",
    ],
}

CATEGORIES = tuple(QUESTION_BANK)


def list_categories() -> list[str]:
    return list(QUESTION_BANK)


def questions_for(category: str) -> list[str]:
    return list(QUESTION_BANK.get(category, []))


def all_questions() -> list[tuple[str, str]]:
    """Every (category, question) pair in the bank."""
    return [(cat, q) for cat, qs in QUESTION_BANK.items() for q in qs]


@dataclass
class MockInterview:
    """One practice session: questions in, answers recorded, review out."""

    provider: object | None = None
    categories: list[str] | None = None
    count: int = 5
    seed: int | None = None
    asked: list[dict] = field(default_factory=list)
    current: str | None = None

    def __post_init__(self):
        cats = self.categories or ["behavioural", "technical_python"]
        pool = [q for cat in cats for q in QUESTION_BANK.get(cat, [])]
        rng = random.Random(self.seed)
        rng.shuffle(pool)
        self._queue = pool[: max(1, self.count)]

    def next_question(self) -> str | None:
        """Take the next question, or None when the session is done."""
        if not self._queue:
            self.current = None
            return None
        self.current = self._queue.pop(0)
        return self.current

    def submit_answer(self, answer: str) -> None:
        """Record the user's spoken/typed answer to the current question."""
        if self.current is None:
            return
        self.asked.append({"question": self.current,
                           "answer": (answer or "").strip()})
        self.current = None

    def remaining(self) -> int:
        return len(self._queue)

    def finish(self) -> dict:
        """Review the session: which answers were solid, which were thin.

        Tries the LLM first (short JSON prompt); on any failure falls back
        to a plain heuristic — an answer under 15 words is thin, 25+ words
        with a concrete detail is solid.
        """
        review = self._llm_review() if self.provider is not None else None
        if review is not None:
            return review
        return self._heuristic_review()

    # -- review paths --------------------------------------------------------
    def _heuristic_review(self) -> dict:
        well, thin = [], []
        for item in self.asked:
            words = len(item["answer"].split())
            detail = bool(re.search(
                r"\d|for example|for instance|because|so i |then i ",
                item["answer"].lower()))
            (well if words >= 25 and detail else thin
             if words < 15 else well).append(item["question"])
        tips = []
        if thin:
            tips.append("Thin answers were short — add one concrete example "
                        "with a number or an outcome next time.")
        if well:
            tips.append("Keep the structure of your solid answers: "
                        "situation, what you did, what happened.")
        if not self.asked:
            tips.append("No answers recorded — try a session and answer "
                        "each question out loud.")
        return {"well_answered": well, "thin": thin, "tips": tips,
                "method": "heuristic"}

    def _llm_review(self) -> dict | None:
        transcript = "\n".join(
            f"Q: {item['question']}\nA: {item['answer'] or '(no answer)'}"
            for item in self.asked) or "(no answers recorded)"
        messages = [
            {"role": "system", "content": (
                "You review a mock interview. Reply with JSON only: "
                '{"well_answered": ["question", ...], "thin": ["question", '
                '...], "tips": ["one short tip", ...]}. An answer is thin '
                "if it is very short, vague, or dodges the question.")},
            {"role": "user", "content": transcript},
        ]
        try:
            raw = self.provider.complete(messages, max_tokens=400)
        except Exception:
            return None
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            data = json.loads(cleaned)
            return {"well_answered": list(data.get("well_answered", [])),
                    "thin": list(data.get("thin", [])),
                    "tips": list(data.get("tips", [])),
                    "method": "llm"}
        except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
            return None
