"""Launcher: loads a local .env next to the executable, then starts the app.

Used by the PyInstaller one-file binary so people can run the copilot
without installing Python. Clean shutdown on Ctrl+C.
"""

from __future__ import annotations

import os
import signal
import sys
from pathlib import Path


def load_dotenv(path: Path | None = None) -> Path | None:
    """Load KEY=VALUE lines from a .env file next to the exe (or the cwd).

    Existing environment variables win — a .env file never overwrites them.
    Returns the file that was loaded, or None.
    """
    here = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    candidates = [path] if path else [here / ".env", Path.cwd() / ".env"]
    for candidate in candidates:
        if candidate and candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
            return candidate
    return None


def main() -> int:
    load_dotenv()
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    from interview_copilot.main import main as app_main
    return app_main()


if __name__ == "__main__":
    raise SystemExit(main())
