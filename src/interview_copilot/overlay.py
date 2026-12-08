"""Overlay state (pure logic, no Qt) + the PyQt6 overlay window.

The overlay is a small always-on-top, frameless, semi-transparent window
showing the latest heard question and the AI's answer. The *state* object is
kept separate from the Qt widget so it can be tested without a GUI.

Stealth — what is real and what is not:
* Windows: ``SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)`` hides
  the window from screen capture and most screen-sharing tools. This is a
  real OS API and it is applied when running on Windows.
* macOS / Linux: there is NO equivalent public API. On those systems the
  overlay is simply small, dark, borderless and movable — it can still be
  seen if it is inside the shared area. The README says this plainly.
* Nothing in this app can hide the window from a person looking over your
  shoulder, and some capture tools ignore the affinity flag. Never rely on
  stealth alone.
"""

from __future__ import annotations

import ctypes
import platform
import sys
from dataclasses import dataclass, field

WDA_EXCLUDEFROMCAPTURE = 0x00000011


@dataclass
class OverlayState:
    """All overlay behaviour that does not need Qt."""

    visible: bool = True
    click_through: bool = False
    opacity: float = 0.92
    muted: bool = False
    listening: bool = False
    question: str = ""
    answer: str = ""
    status: str = "Ready — press Ctrl+Shift+H to hide"
    width: int = 420
    height: int = 260
    x: int = 100
    y: int = 100

    def toggle_visible(self) -> bool:
        self.visible = not self.visible
        return self.visible

    def toggle_click_through(self) -> bool:
        self.click_through = not self.click_through
        return self.click_through

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        return self.muted

    def set_opacity(self, value: float) -> float:
        self.opacity = min(1.0, max(0.3, float(value)))
        return self.opacity

    def set_qa(self, question: str, answer: str = "") -> None:
        self.question = question
        if answer:
            self.answer = answer

    def clear(self) -> None:
        self.question = ""
        self.answer = ""
        self.status = "Cleared — listening…"


def apply_capture_exclusion(window_id: int) -> bool:
    """Hide a window from screen capture on Windows. Returns success.

    Returns False on every other OS (no equivalent API) — the caller must
    not claim stealth there.
    """
    if platform.system() != "Windows":
        return False
    try:
        user32 = ctypes.windll.user32
        result = user32.SetWindowDisplayAffinity(
            ctypes.c_void_p(window_id), ctypes.c_uint(WDA_EXCLUDEFROMCAPTURE))
        return bool(result)
    except Exception:
        return False


def stealth_supported() -> tuple[bool, str]:
    """(supported, explanation) for the current OS."""
    system = platform.system()
    if system == "Windows":
        return True, ("Windows: SetWindowDisplayAffinity "
                      "(WDA_EXCLUDEFROMCAPTURE) is applied — the overlay is "
                      "hidden from screen capture and most screen shares.")
    if system == "Darwin":
        return False, ("macOS: no public API hides a window from screen "
                       "capture. The overlay is small and movable — keep it "
                       "outside the shared area.")
    return False, ("Linux: no public API hides a window from screen "
                   "capture. The overlay is small and movable — keep it "
                   "outside the shared area.")


# --------------------------------------------------------------------------
# Qt overlay — only imported when PyQt6 is present.
# --------------------------------------------------------------------------

def create_overlay_window(state: OverlayState):
    """Build the PyQt6 overlay widget. Raises ImportError without PyQt6."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

    class OverlayWindow(QWidget):
        def __init__(self, overlay_state: OverlayState):
            super().__init__()
            self.state = overlay_state
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setWindowOpacity(self.state.opacity)
            self.setGeometry(self.state.x, self.state.y,
                             self.state.width, self.state.height)
            self._drag_pos = None

            self.question_label = QLabel("Listening…")
            self.question_label.setWordWrap(True)
            self.answer_label = QLabel("")
            self.answer_label.setWordWrap(True)
            self.status_label = QLabel(self.state.status)
            self.copy_btn = QPushButton("Copy answer")
            self.copy_btn.clicked.connect(self._copy_answer)
            self.answer_btn = QPushButton("Answer (Ctrl+Shift+A)")
            self.answer_btn.clicked.connect(self._on_answer)
            self.answer_callback = None  # set by main.py -> copilot.answer_pending
            self.hide_btn = QPushButton("Hide (Ctrl+Shift+H)")
            self.hide_btn.clicked.connect(self.hide)

            layout = QVBoxLayout(self)
            layout.addWidget(self.question_label)
            layout.addWidget(self.answer_label)
            layout.addWidget(self.status_label)
            layout.addWidget(self.copy_btn)
            layout.addWidget(self.answer_btn)
            layout.addWidget(self.hide_btn)
            self.setStyleSheet(
                "background-color: rgba(17, 24, 39, 235); color: #f3f4f6;"
                "border-radius: 10px; font-size: 13px;")
            self.question_label.setStyleSheet(
                "color: #93c5fd; font-weight: bold;")
            self.answer_label.setStyleSheet("color: #f3f4f6;")
            self.status_label.setStyleSheet(
                "color: #9ca3af; font-size: 11px;")
            self._refresh()

        def _copy_answer(self):
            from PyQt6.QtWidgets import QApplication
            QApplication.clipboard().setText(self.state.answer)

        def _on_answer(self):
            if self.answer_callback is not None:
                self.answer_callback()
                self._refresh()

        def _refresh(self):
            self.question_label.setText(
                f"Q: {self.state.question}" if self.state.question
                else "Listening…")
            self.answer_label.setText(self.state.answer)
            self.status_label.setText(self.state.status)
            self.setWindowOpacity(self.state.opacity)

        def update_qa(self, question: str, answer: str = ""):
            self.state.set_qa(question, answer)
            self._refresh()

        def set_status(self, status: str):
            self.state.status = status
            self._refresh()

        def set_click_through(self, enabled: bool):
            self.state.click_through = enabled
            flag = Qt.WindowType.WindowTransparentForInput
            self.setWindowFlag(flag, enabled)
            self.show()

        def mousePressEvent(self, event):  # noqa: N802
            self._drag_pos = event.globalPosition().toPoint()

        def mouseMoveEvent(self, event):  # noqa: N802
            if self._drag_pos is not None:
                delta = event.globalPosition().toPoint() - self._drag_pos
                self.move(self.pos() + delta)
                self._drag_pos = event.globalPosition().toPoint()

        def mouseReleaseEvent(self, event):  # noqa: N802
            self._drag_pos = None
            self.state.x, self.state.y = self.pos().x(), self.pos().y()

        def showEvent(self, event):  # noqa: N802
            super().showEvent(event)
            apply_capture_exclusion(int(self.winId()))

    return OverlayWindow(state)
