"""Settings dialog (PyQt6): provider, API keys, model, style, mic device."""

from __future__ import annotations

from .audio_capture import list_devices
from .config import (
    ANSWER_STYLES, DEFAULT_MODELS, LANGUAGE_NAMES, PROVIDERS,
    QUESTION_STRICTNESS_LEVELS, Settings, WHISPER_LANGUAGES, mask_key,
)
from .context import load_resume_file
from .providers import available_models, make_provider


def open_settings_dialog(settings: Settings, parent=None):
    """Show the settings panel and return the updated Settings (or None).

    Raises ImportError when PyQt6 is not installed.
    """
    from PyQt6.QtWidgets import (
        QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
        QFormLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTextEdit,
        QVBoxLayout,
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

            self.lang_box = QComboBox()
            for code, name in WHISPER_LANGUAGES:
                self.lang_box.addItem(f"{name} ({code})", code)
            idx = self.lang_box.findData(current.language)
            if idx >= 0:
                self.lang_box.setCurrentIndex(idx)
            form.addRow("Session language:", self.lang_box)

            self.auto_box = QCheckBox("Auto Answer (answer as soon as a "
                                      "question is detected)")
            self.auto_box.setChecked(current.auto_answer)
            self.auto_box.setToolTip(
                "Off: detected questions wait for you to press Answer "
                "(Ctrl+Shift+A). On: answers fire by themselves.")
            form.addRow("", self.auto_box)

            self.save_box = QCheckBox("Save session transcripts to disk")
            self.save_box.setChecked(current.save_transcripts)
            self.save_box.setToolTip(
                "Off: nothing is written to disk — the transcript lives "
                "only in memory for this session.")
            form.addRow("", self.save_box)

            self.session_model_box = QComboBox()
            for provider, model in available_models(current):
                self.session_model_box.addItem(f"{provider} — {model}",
                                               (provider, model))
            current_pair = (current.session_provider or current.provider,
                            current.session_model
                            or current.model_for(current.session_provider
                                                 or current.provider))
            idx = self.session_model_box.findData(current_pair)
            if idx >= 0:
                self.session_model_box.setCurrentIndex(idx)
            self.session_model_box.setToolTip(
                "Per-session model. Only providers with a key set are "
                "listed, plus the offline mock.")
            form.addRow("Session model:", self.session_model_box)

            self.resume_label = QLabel(
                current.resume_source or "No resume loaded")
            self._resume_text = current.resume_text
            self._resume_source = current.resume_source
            self.resume_btn = QPushButton("Load resume (.txt / .md / .pdf)")
            self.resume_btn.clicked.connect(self._load_resume)
            form.addRow(self.resume_btn, self.resume_label)

            self.jd_edit = QTextEdit()
            self.jd_edit.setPlainText(current.job_description)
            self.jd_edit.setPlaceholderText(
                "Paste the job description here — answers are tailored "
                "to this role.")
            self.jd_edit.setMaximumHeight(90)
            form.addRow("Job description:", self.jd_edit)

            self.only_questions_box = QCheckBox(
                "Answer only detected questions")
            self.only_questions_box.setChecked(current.answer_only_questions)
            self.only_questions_box.setToolTip(
                "When on, small talk and statements are shown and logged "
                "but never sent to the AI, saving time and API cost.")
            form.addRow("", self.only_questions_box)

            self.strictness_box = QComboBox()
            self.strictness_box.addItems(list(QUESTION_STRICTNESS_LEVELS))
            self.strictness_box.setCurrentText(current.question_strictness)
            self.strictness_box.setToolTip(
                "Strict: needs strong evidence to call something a "
                "question (more AI checks). Lenient: accepts weaker "
                "evidence (fewer checks, more answers).")
            form.addRow("Question strictness:", self.strictness_box)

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

        def _load_resume(self):
            path, _ = QFileDialog.getOpenFileName(
                self, "Load resume", "",
                "Resumes (*.txt *.md *.pdf);;All files (*)")
            if not path:
                return
            text, error = load_resume_file(path)
            if error:
                self.resume_label.setText(f"Could not load: {error}")
                return
            from pathlib import Path as _Path
            self._resume_text = text
            self._resume_source = _Path(path).name
            self.resume_label.setText(
                f"{self._resume_source} ({len(text)} chars)")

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
            current.language = self.lang_box.currentData() or "en"
            current.auto_answer = self.auto_box.isChecked()
            current.save_transcripts = self.save_box.isChecked()
            pair = self.session_model_box.currentData()
            if pair:
                current.session_provider, current.session_model = pair
            if getattr(self, "_resume_text", ""):
                current.resume_text = self._resume_text
                current.resume_source = self._resume_source
            current.job_description = self.jd_edit.toPlainText().strip()
            current.answer_only_questions = self.only_questions_box.isChecked()
            current.question_strictness = self.strictness_box.currentText()
            current.whisper_model = self.whisper_box.currentText()
            current.mic_device = self.mic_box.currentData()
            return current

    dialog = SettingsDialog(settings)
    if dialog.exec():
        return dialog.collect()
    return None
