"""Free Interview Copilot — run the desktop app."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from interview_copilot.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
