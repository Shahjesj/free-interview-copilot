"""Hotkeys and the optional question screenshot (OCR).

Hotkeys use the ``keyboard`` package when it is installed (global hotkeys
that work even when the overlay is not focused). Without it, the app falls
back to Qt shortcuts that work while the overlay is focused — the app still
runs, and the README says so. On Linux the ``keyboard`` package needs access
to /dev/input, which usually means running as root or adding the user to the
``input`` group; that is documented, not hidden.

Screenshot-the-question uses ``mss`` + ``pytesseract`` when both are
installed; otherwise the feature reports itself as unavailable instead of
pretending to work.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HotkeyManager:
    """Registers hotkeys; every registration records success or the reason."""

    toggle_hotkey: str = "ctrl+shift+h"
    answer_hotkey: str = "ctrl+shift+a"
    callbacks: dict = field(default_factory=dict)
    registered: dict = field(default_factory=dict)
    backend: str = "none"

    def register(self, hotkey: str, name: str, callback) -> bool:
        """Register one hotkey. Returns True when it actually registered."""
        self.callbacks[name] = callback
        try:
            import keyboard  # type: ignore
        except ImportError:
            self.registered[name] = False
            self.backend = "qt-fallback"
            return False
        try:
            keyboard.add_hotkey(hotkey, callback)
            self.registered[name] = True
            self.backend = "keyboard"
            return True
        except Exception as exc:  # noqa: BLE001 - permission errors etc.
            self.registered[name] = False
            self.backend = f"failed: {exc}"
            return False

    def register_defaults(self, on_toggle, on_answer) -> dict:
        self.register(self.toggle_hotkey, "toggle", on_toggle)
        self.register(self.answer_hotkey, "answer", on_answer)
        return dict(self.registered)

    def unregister_all(self) -> None:
        try:
            import keyboard  # type: ignore
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        self.registered.clear()


def ocr_available() -> tuple[bool, str]:
    """Check whether screenshot-OCR can run on this machine."""
    try:
        import mss  # noqa: F401
    except ImportError:
        return False, "mss is not installed (pip install mss)"
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False, "pytesseract is not installed (pip install pytesseract)"
    import shutil
    if shutil.which("tesseract") is None:
        return False, "tesseract binary not found on PATH"
    return True, "ready"


def screenshot_question_text() -> tuple[str, str]:
    """Capture the screen and OCR it. Returns (text, error).

    ``error`` is empty on success. When OCR is unavailable the caller gets a
    plain explanation instead of a crash.
    """
    ok, reason = ocr_available()
    if not ok:
        return "", f"OCR unavailable: {reason}"
    import mss
    import pytesseract
    from PIL import Image
    with mss.mss() as shot:
        raw = shot.grab(shot.monitors[1])
        image = Image.frombytes("RGB", raw.size, raw.rgb)
    text = pytesseract.image_to_string(image).strip()
    return text, ""
