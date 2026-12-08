"""Free Interview Copilot — one-file launcher entry point for PyInstaller."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from interview_copilot.launcher import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
