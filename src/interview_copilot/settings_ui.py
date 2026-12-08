"""Settings dialog (PyQt6): provider, API keys, model, style, mic device."""

from __future__ import annotations

from .audio_capture import list_devices
from .config import ANSWER_STYLES, DEFAULT_MODELS, PROVIDERS, Settings, mask_key
from .providers import make_provider


def open_settings_dialog(settings: Settings, parent=None):
    """Show the settings panel and return the updated Settings (or None).

    Raises ImportError when PyQt6 is not installed.
    """
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
        QMessageBox, QPushButton, QVBoxLayout,
    )

    class SettingsDialog(QDialog):
        def __init__(self, current: Settings):
            super().__init__(parent)
            self.settings = current
            self.setWindowTitle("Interview Copilot — Settings")
            self.resize(480, 420)
            layout = QVBoxLayout(self)
            form = QFormLayout()

            self.provider_box = QComboBox()
            self.provider_box.addItems(list(PROVIDERS))
            self.provider_box.setCurrentText(current.provider)
            self.provider_box.currentTextChanged.connect(self._refresh_key_hint)
            form.addRow("AI provider:", self.provider_box)

            self.key_edits = {}
            for provider in PROVIDERS:
                edit = QLineEdit()
                edit.setEchoMode(QLineEdit.EchoMode.Password)
                edit.setPlaceholderText("Paste your API key here")
                if current.api_keys.get(provider):
                    edit.setText(current.api_keys[provider])
                self.key_edits[provider] = edit
                form.addRow(f"{provider.title()} key:", edit)

            self.key_hint = QLabel("")
            form.addRow("", self.key_hint)

            self.model_edit = QLineEdit(current.model_for())
            form.addRow("Model:", self.model_edit)

            self.style_box = QComboBox()
            self.style_box.addItems(list(ANSWER_STYLES))
            self.style_box.setCurrentText(current.answer_style)
            form.addRow("Answer style:", self.style_box)

            self.lang_edit = QLineEdit(current.language)
            form.addRow("Language (e.g. en):", self.lang_edit)

            self.whisper_box = QComboBox()
            self.whisper_box.addItems(["tiny", "base", "small", "medium"])
            self.whisper_box.setCurrentText(current.whisper_model)
            form.addRow("Whisper model:", self.whisper_box)

            self.mic_box = QComboBox()
            self.mic_box.addItem("Default microphone", None)
            for dev in list_devices():
                label = f"{dev.name} (loopback)" if dev.is_loopback else dev.name
                self.mic_box.addItem(label, dev.index)
            if current.mic_device is not None:
                idx = self.mic_box.findData(current.mic_device)
                if idx >= 0:
                    self.mic_box.setCurrentIndex(idx)
            form.addRow("Microphone:", self.mic_box)

            layout.addLayout(form)
            self.test_btn = QPushButton("Test API key")
            self.test_btn.clicked.connect(self._test_key)
            layout.addWidget(self.test_btn)
            self.test_result = QLabel("")
            layout.addWidget(self.test_result)
            buttons = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Save
                | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self.accept)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)
            self._refresh_key_hint()

        def _refresh_key_hint(self):
            provider = self.provider_box.currentText()
            source = self.settings.key_source(provider)
            key = self.settings.api_key_for(provider)
            self.key_hint.setText(
                f"Key source: {source}"
                + (f" ({mask_key(key)})" if key else " — no key set"))

        def _test_key(self):
            provider = self.provider_box.currentText()
            key = self.key_edits[provider].text().strip()
            if not key:
                self.test_result.setText("Paste a key first.")
                return
            try:
                ok, msg = make_provider(
                    provider, key, self.model_edit.text().strip()).test_key()
                self.test_result.setText(
                    f"{'✓ Key works' if ok else '✗ Key failed'}: {msg}")
            except Exception as exc:  # noqa: BLE001 - show it, don't crash
                self.test_result.setText(f"✗ Error: {exc}")

        def collect(self) -> Settings:
            current = self.settings
            current.provider = self.provider_box.currentText()
            for provider, edit in self.key_edits.items():
                value = edit.text().strip()
                if value:
                    current.api_keys[provider] = value
                else:
                    current.api_keys.pop(provider, None)
            current.models[current.provider] = (
                self.model_edit.text().strip()
                or DEFAULT_MODELS[current.provider])
            current.answer_style = self.style_box.currentText()
            current.language = self.lang_edit.text().strip() or "en"
            current.whisper_model = self.whisper_box.currentText()
            current.mic_device = self.mic_box.currentData()
            return current

    dialog = SettingsDialog(settings)
    if dialog.exec():
        return dialog.collect()
    return None
