"""Resume + job-description context (local only).

The user can load a resume (txt / md / pdf) and paste a job description
before a session. Both are stored only in the local settings file and are
sent to the LLM as part of the answer prompt, so answers reference the
user's real background and the actual role instead of generic filler.

Nothing here uploads anything anywhere.
"""

from __future__ import annotations

from pathlib import Path

MAX_CONTEXT_CHARS = 4000


def load_resume_file(path: str | Path) -> tuple[str, str]:
    """Read a resume file. Returns (text, error); error is empty on success.

    .txt and .md are read directly. .pdf needs ``pypdf`` installed; without
    it the caller gets a plain explanation instead of a crash.
    """
    path = Path(path)
    if not path.exists():
        return "", f"Resume file not found: {path}"
    suffix = path.suffix.lower()
    try:
        if suffix in (".txt", ".md"):
            return path.read_text(encoding="utf-8", errors="ignore"), ""
        if suffix == ".pdf":
            try:
                from pypdf import PdfReader
            except ImportError:
                return "", ("PDF resumes need pypdf installed "
                            "(pip install pypdf) — or save it as .txt")
            reader = PdfReader(str(path))
            text = "\n".join((page.extract_text() or "")
                             for page in reader.pages)
            return text.strip(), ""
        return "", f"Unsupported resume format {suffix!r} — use .txt, .md or .pdf"
    except OSError as exc:
        return "", f"Could not read resume: {exc}"


def build_context_block(resume_text: str = "",
                        job_description: str = "") -> str:
    """The prompt block grounding answers in the user's background.

    Returns "" when there is no context at all. Text is truncated so the
    prompt stays small and fast.
    """
    parts = []
    if (resume_text or "").strip():
        parts.append("CANDIDATE RESUME (use their real experience, "
                     "never invent jobs or skills):\n"
                     + resume_text.strip()[:MAX_CONTEXT_CHARS])
    if (job_description or "").strip():
        parts.append("JOB DESCRIPTION (tailor the answer to this role):\n"
                     + job_description.strip()[:MAX_CONTEXT_CHARS])
    if not parts:
        return ""
    return ("\n\n---\nUse this context when answering. Refer to the "
            "candidate's actual experience and the role above; if the "
            "context does not cover something, say so briefly instead of "
            "inventing it.\n" + "\n\n".join(parts))
