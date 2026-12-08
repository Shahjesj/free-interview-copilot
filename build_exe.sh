#!/usr/bin/env bash
# Build the one-file Free Interview Copilot binary with PyInstaller.
# Output: dist/FreeInterviewCopilot (Linux) / dist/FreeInterviewCopilot.exe (Windows)
# Note: the Windows .exe can only be built on Windows — use the GitHub
# Actions workflow (.github/workflows/build-exe.yml) on a Release instead.
set -e
cd "$(dirname "$0")"
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm interview_copilot.spec
echo "Built: dist/FreeInterviewCopilot*"
ls -lh dist/
