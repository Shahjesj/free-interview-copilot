# Free Interview Copilot

**An invisible AI interview assistant — free, open source, running on your own computer.**

It listens to interview questions in real time, thinks with an AI you choose, and shows short answers on a small overlay window that stays hidden from screen sharing — so the interviewer never sees it.

> **Not affiliated with Parakeet AI.** This is an original, open-source project *inspired by* the idea of an invisible interview copilot. No Parakeet code, branding, or assets were used.

![Overlay screenshot](docs/screenshot-overlay.png)

## How it works (plain words)

1. **It listens.** Your microphone is captured and transcribed on your own computer with faster-whisper (local AI, no audio leaves your machine).
2. **It thinks.** The transcribed question is sent to the AI provider you picked — Gemini, OpenAI, or Anthropic — using *your own API key*.
3. **It answers.** A short, interview-ready answer appears in a small dark overlay: 2–4 sentences, with a STAR bullet outline for behavioural questions and a code block for coding questions.
4. **It stays hidden.** On Windows the overlay is hidden from screen capture. On macOS/Linux there is no equivalent feature — see *Honest limitations* below.

## Quick start

```bash
git clone https://github.com/Shahjesj/free-interview-copilot.git
cd free-interview-copilot
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

On first run the settings panel asks for your AI API key (Gemini, OpenAI, or Anthropic — only the one you use). Or put it in a `.env` file next to the app:

```bash
cp .env.example .env   # then fill in ONE key
```

### One-click binary (no Python needed)

Download `FreeInterviewCopilot.exe` (Windows) or `FreeInterviewCopilot` (Linux) from the [Releases](https://github.com/Shahjesj/free-interview-copilot/releases) page, put a `.env` file with your key next to it, and double-click. Windows users can also use `run.bat`.

## Features

- **Real-time listening** — mic capture via PortAudio; continuous local transcription with faster-whisper (`tiny` model by default, ~75 MB download). The latest heard question shows in the overlay. System-audio loopback: pick a loopback/monitor device in settings on Windows (WASAPI loopback) or Linux (PulseAudio `.monitor`); macOS needs a virtual device like BlackHole (not bundled).
- **Your AI, your key** — pluggable providers (Gemini / OpenAI / Anthropic), selectable per run, model choice in settings. Keys come from env vars or the settings file only, are stored with 0600 permissions, are masked in the UI, and are never written to logs (every log line passes through a key redactor).
- **Stealth overlay** — always-on-top, frameless, semi-transparent PyQt6 window. Click-through toggle, drag to move, opacity control, show/hide with **Ctrl+Shift+H**. On Windows, `SetWindowDisplayAffinity` (`WDA_EXCLUDEFROMCAPTURE`) hides it from screen capture and most screen shares.
- **Hotkeys** — hide/show `Ctrl+Shift+H`, "answer this" `Ctrl+Shift+A`, push-to-talk/mute mic, clear history, copy answer. Global hotkeys need the optional `keyboard` package; without it, shortcuts work while the overlay is focused.
- **Screenshot the question (OCR)** — optional; needs `mss` + `pytesseract` + the `tesseract` binary. If any piece is missing the button reports that instead of pretending.
- **Settings UI** — provider, API key per provider with a Test button, model, language, answer style (concise / detailed / code-first), mic device selection.
- **Session log** — every Q&A pair is appended to a local JSONL file under `~/.local/share/free-interview-copilot/sessions/`, with timestamps, provider, and latency. Nothing is uploaded.

## Honest limitations

- **Stealth is Windows-only, and not absolute.** `WDA_EXCLUDEFROMCAPTURE` is a real Windows API and is applied on Windows. macOS and Linux have **no equivalent public API** — there the overlay is just small, dark and movable; keep it outside the shared area. Some capture tools ignore the flag, and nothing hides the window from someone looking over your shoulder. **Verified in the sandbox:** the flag code path runs and returns False on Linux (correctly — no API there); the Windows path could NOT be verified here because the sandbox is Linux. Do not rely on stealth alone.
- **Transcription is CPU-bound.** The `tiny` model runs at roughly real-time on a modern laptop CPU; `base`/`small` are more accurate but slower. First run downloads the model (~75 MB for `tiny`) from Hugging Face.
- **Latency.** A full loop (hear → transcribe → LLM → overlay) is typically 2–6 seconds depending on the model and your network. The overlay shows "Thinking…" while it waits.
- **No microphone in the sandbox.** Mic capture and the live loop were verified in code and in tests, but this sandbox has no audio input device, so live listening could not be end-to-end tested here. The transcription path WAS verified end-to-end on a real recorded speech sample (see below).
- **OCR is optional.** `tesseract` was not installed in the sandbox, so screenshot-OCR reports itself unavailable there — by design, not a bug.
- **Global hotkeys on Linux** need access to `/dev/input` (usually root or the `input` group); without it, in-window shortcuts are used.
- **This tool is for practice and preparation.** Using it to deceive an interviewer may violate an employer's rules — use your judgment.

## What was actually verified (Dec 8, 2026)

- **34 pytest tests pass** (`pytest tests/ -q` → `34 passed`).
- **Real transcription:** faster-whisper `tiny` transcribed a real recorded speech sample (`tts-sample.wav`, a Kokoro-generated voice) as *"Hello, this is Local Voice Studio. I can speak, transcribe, dictate, make audio books, and dub videos all on your own computer."* — matching the known transcript almost word for word.
- **Answer pipeline:** a real interview question ("Tell me about yourself and your experience with Python") went through the pipeline with a mocked LLM and returned an answer that was shown in the overlay and written to the session log.
- **Overlay screenshot:** rendered offscreen and personally inspected — dark overlay, question in blue, answer in white, status line, Copy/Hide buttons, nothing overlapping (`docs/screenshot-overlay.png`).
- **Linux binary:** built with PyInstaller and run headless in the sandbox (see *Releases* below for the Windows build route).

## Building the one-file binary

```bash
./build_exe.sh          # Linux / macOS — output: dist/FreeInterviewCopilot
```

The Windows `.exe` **cannot be built on Linux**. It is built by GitHub Actions: publish a Release with a tag like `v1.0.0` and the workflow in `.github/workflows/build-exe.yml` builds `FreeInterviewCopilot.exe` on `windows-latest` and the Linux binary on `ubuntu-latest`, uploading both as release assets.

## Tests

```bash
.venv/bin/python -m pytest tests/ -q
```

34 tests cover the provider interface, key redaction, transcription chunking/dedupe, overlay state logic, the answer pipeline (mocked LLM), session logging, and hotkeys.

## Project layout

```
run.py / launcher.py        entry points (GUI / one-file binary)
src/interview_copilot/
  config.py                 settings + key redaction/masking
  providers.py              Gemini / OpenAI / Anthropic / mock
  transcriber.py            faster-whisper + audio chunking
  audio_capture.py          mic via PortAudio, device listing
  answer.py                 question classification + answer pipeline
  overlay.py                overlay state + PyQt6 window + stealth
  settings_ui.py            settings dialog (keys, model, mic, style)
  hotkeys.py                hotkeys + optional screenshot OCR
  session_log.py            per-session JSONL log
  app.py                    orchestrator (mic -> Whisper -> LLM -> overlay)
  main.py                   CLI (GUI / --demo-question / --transcribe)
scripts/e2e_run.py          headless end-to-end verification
```

## License

MIT — see `LICENSE`.
