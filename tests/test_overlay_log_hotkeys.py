"""Tests for overlay state logic, session log, and hotkeys."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from interview_copilot.hotkeys import HotkeyManager, ocr_available  # noqa: E402
from interview_copilot.overlay import (  # noqa: E402
    OverlayState, apply_capture_exclusion, stealth_supported,
)
from interview_copilot.session_log import SessionLog  # noqa: E402


def test_overlay_toggle_visible():
    state = OverlayState(visible=True)
    assert state.toggle_visible() is False
    assert state.toggle_visible() is True


def test_overlay_toggle_click_through_and_mute():
    state = OverlayState()
    assert state.toggle_click_through() is True
    assert state.toggle_mute() is True


def test_overlay_opacity_clamped():
    state = OverlayState()
    assert state.set_opacity(2.0) == 1.0
    assert state.set_opacity(0.0) == 0.3
    assert state.set_opacity(0.5) == 0.5


def test_overlay_set_qa_and_clear():
    state = OverlayState()
    state.set_qa("Why this role?", "Because I love it.")
    assert state.question == "Why this role?"
    assert state.answer == "Because I love it."
    state.clear()
    assert state.question == "" and state.answer == ""


def test_capture_exclusion_false_off_windows():
    import platform
    if platform.system() != "Windows":
        assert apply_capture_exclusion(12345) is False


def test_stealth_supported_reports_os_truthfully():
    import platform
    supported, note = stealth_supported()
    assert supported == (platform.system() == "Windows")
    assert isinstance(note, str) and len(note) > 10


def test_session_log_writes_and_reads_jsonl(tmp_path):
    log = SessionLog(directory=tmp_path)
    entry = log.add("Tell me about yourself", "I am a Python dev",
                    "mock", "mock", 12, "general")
    assert entry["question"] == "Tell me about yourself"
    assert log.entries == 1
    assert log.path.exists()
    rows = log.read_all()
    assert len(rows) == 1 and rows[0]["answer"] == "I am a Python dev"


def test_session_log_redacts_keys(tmp_path):
    log = SessionLog(directory=tmp_path)
    entry = log.add("q", "my key is sk-abcdefgh12345678", "mock", "mock")
    assert "sk-abcdefgh12345678" not in entry["answer"]
    assert "[REDACTED_API_KEY]" in entry["answer"]


def test_hotkey_manager_without_keyboard_lib(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "keyboard":
            raise ImportError("no keyboard lib")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    manager = HotkeyManager()
    assert manager.register("ctrl+shift+h", "toggle", lambda: None) is False
    assert manager.backend == "qt-fallback"


def test_ocr_available_reports_reason():
    ok, reason = ocr_available()
    assert isinstance(ok, bool)
    assert isinstance(reason, str) and reason
