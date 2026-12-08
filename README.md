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
- **Speaker labels** — the transcript separates **Interviewer** (system audio / loopback) from **You** (microphone), and the log records who said what. With mic only, everything is honestly labelled "You" and the app says so — it never pretends to know who is speaking when it cannot tell.
- **Question detection** — the app only spends an AI call on an actual question. Every heard utterance is classified as QUESTION or NOT_QUESTION with a confidence score and a reason. Small talk, filler ("okay", "thanks", "let me think"), and interviewer statements ("Our team is based in London", "We'll be in touch") are shown in the overlay as "Not a question — skipped" and logged, but never sent to the LLM. See *Questions vs non-questions* below.
- **Auto Answer + manual Answer** — when a question is detected, Auto Answer (ON by default in live sessions) fires the answer by itself; turn it off and questions wait for you to press **Answer** (overlay button or `Ctrl+Shift+A`). The toggle lives in settings and the overlay always shows which mode is on.
- **Your AI, your key** — pluggable providers (Gemini / OpenAI / Anthropic), selectable per run, model choice in settings. Keys come from env vars or the settings file only, are stored with 0600 permissions, are masked in the UI, and are never written to logs (every log line passes through a key redactor).
- **Per-session model picker** — pick the answer model for this session from the providers you actually have a key for (e.g. GPT-4o, Claude Sonnet, Gemini Flash) — plus the offline mock. Providers without a key are not listed.
- **Resume + job description context** — load your resume (.txt / .md / .pdf) and paste the job description before a session. Answers reference your real background and the actual role instead of generic filler. Both stay in the local settings file; nothing is uploaded.
- **Coding support** — coding questions get a structured breakdown: approach, pseudocode/code, time and space complexity, and edge cases. For a problem shown on screen, the screenshot/OCR path reads it and answers from that text (needs `mss` + `pytesseract` + the `tesseract` binary; otherwise it reports unavailable).
- **Session language** — one language per session from 70+ Whisper languages in a dropdown (English, Hindi, Spanish, French, German, Japanese, Chinese, …). Transcription and answers both follow it.
- **Saved transcripts toggle** — session transcripts are saved to a local JSONL file only when the toggle is on; turn it off and nothing is written to disk at all.
- **Prep tools (in-app)** — **Mock interview mode**: an AI interviewer asks questions from the built-in question bank, you answer out loud, and afterwards you get a short review of which answers were solid and which were thin. **Question bank**: real-style questions grouped by category — behavioural, technical/Python, system design — plus sets by company type (startup, big tech, finance).
- **Stealth overlay** — always-on-top, frameless, semi-transparent PyQt6 window. Click-through toggle, drag to move, opacity control, show/hide with **Ctrl+Shift+H**. On Windows, `SetWindowDisplayAffinity` (`WDA_EXCLUDEFROMCAPTURE`) hides it from screen capture and most screen shares. Every answer shows its latency in the status line, so you can see whether you are inside the 2–4 second target.
- **Hotkeys** — hide/show `Ctrl+Shift+H`, "answer this" `Ctrl+Shift+A`, push-to-talk/mute mic, clear history, copy answer. Global hotkeys need the optional `keyboard` package; without it, shortcuts work while the overlay is focused.
- **Settings UI** — provider, API key per provider with a Test button, model, language, answer style (concise / detailed / code-first), mic + loopback device selection, Auto Answer, question detection toggle and strictness, resume and job description.
- **Session log** — every Q&A pair (and every skipped non-question, with its classification and confidence) is appended to a local JSONL file under `~/.local/share/free-interview-copilot/sessions/`, with timestamps, speaker, provider, and latency. Nothing is uploaded.

### Questions vs non-questions

| Heard | Verdict | Why |
|---|---|---|
| "What is your experience with Python?" | QUESTION (85%) | Starts with a wh-word and ends with "?" |
| "Can you work weekends?" | QUESTION (85%) | Yes/no question, ends with "?" |
| "Tell me about yourself" | QUESTION (65%) | Interview prompt — it expects an answer |
| "And your Python experience?" | QUESTION (via AI check) | Fragment with "?" — too unclear for rules, so the AI decides |
| "Thanks, that was great" | NOT A QUESTION (95%) | Filler / small talk |
| "Okay" / "Let me think about that" | NOT A QUESTION (95%) | Filler |
| "Our team is based in London" | NOT A QUESTION | Interviewer statement |
| "We'll be in touch" | NOT A QUESTION (95%) | Closing small talk |

How it decides: fast local rules first (a "?", wh-words, auxiliaries like can/could/would, interview prompts like "tell me about" / "walk me through" / "describe a time"). Obvious cases never cost an AI call. Unclear ones in the middle go to the AI you configured, with a tiny JSON prompt; if the AI reply is unusable, the rules decide. **Strictness** (settings: strict / balanced / lenient) moves the bar — strict sends more borderline utterances to the AI, lenient answers more of them directly. The **"Answer only detected questions"** toggle (default ON) turns the whole filter off: with it off, everything is answered like before.

### What this clone does NOT have (by design)

This is a free, local tool — no payments, no credits, no accounts, no cloud sync, no resume maker, and no AI headshots. There is nothing to buy and nothing to subscribe to. If a feature needs an account or a payment, it is not in this app.

## Honest limitations

- **Stealth is Windows-only, and not absolute.** `WDA_EXCLUDEFROMCAPTURE` is a real Windows API and is applied on Windows. macOS and Linux have **no equivalent public API** — there the overlay is just small, dark and movable; keep it outside the shared area. Some capture tools ignore the flag, and nothing hides the window from someone looking over your shoulder. **Verified in the sandbox:** the flag code path runs and returns False on Linux (correctly — no API there); the Windows path could NOT be verified here because the sandbox is Linux. Do not rely on stealth alone.
- **Question detection is heuristic + AI-assisted, and it can misread.** Rhetorical questions ("Isn't this a great company?") can be answered as if they were real questions. Questions with no question words and no "?" — bare fragments like "And your Python experience" — score too low for the rules and are skipped without an AI check. Accented or mumbled phrasing that Whisper transcribes without the "?" is judged on the words alone. When in doubt, turn the strictness up, or turn the filter off and answer everything.
- **Speaker labels come from the audio source, not from voice recognition.** Mic = you, loopback = interviewer. If the interviewer and you share one mic, or if no loopback device is set up, the app cannot tell you apart — it says so in the status line and labels everything "You". There is no speaker-diarisation model here.
- **Real AI answers need your key.** No real API key exists in the sandbox, so every LLM call here was verified with the offline mock provider. Real-provider answers (Gemini / OpenAI / Anthropic) are unverified until you add a key and run a session.
- **Transcription is CPU-bound.** The `tiny` model runs at roughly real-time on a modern laptop CPU; `base`/`small` are more accurate but slower. First run downloads the model (~75 MB for `tiny`) from Hugging Face.
- **Latency.** A full loop (hear → transcribe → LLM → overlay) is typically 2–6 seconds depending on the model and your network. The overlay shows "Thinking…" while it waits, and the exact latency of every answer in the status line.
- **No microphone in the sandbox.** Mic capture and the live loop were verified in code and in tests, but this sandbox has no audio input device, so live listening could not be end-to-end tested here. The transcription path WAS verified end-to-end on a real recorded speech sample (see below).
- **OCR is optional.** `tesseract` was not installed in the sandbox, so screenshot-OCR reports itself unavailable there — by design, not a bug.
- **Global hotkeys on Linux** need access to `/dev/input` (usually root or the `input` group); without it, in-window shortcuts are used.
- **This tool is for practice and preparation.** Using it to deceive an interviewer may violate an employer's rules — use your judgment.

## What was actually verified (Dec 8, 2026)

- **71 pytest tests pass** (`pytest tests/ -q` → `71 passed`).
- **Real transcription:** faster-whisper `tiny` transcribed a real recorded speech sample (`tts-sample.wav`, a Kokoro-generated voice) as *"Hello, this is Local Voice Studio. I can speak, transcribe, dictate, make audio books, and dub videos all on your own computer."* — matching the known transcript almost word for word.
- **Answer pipeline:** a real interview question ("Tell me about yourself and your experience with Python") went through the pipeline with a mocked LLM and returned an answer that was shown in the overlay and written to the session log.
- **Question detection:** a mixed list of 3 questions + 3 non-questions went through the pipeline with the mocked LLM — only the questions produced answers, the non-questions were skipped with no LLM call, and the session log records every classification with its confidence.
- **Parakeet-style features:** resume + job-description context appears in the prompt; speaker labels render as "Interviewer:" / "You:"; Auto Answer OFF holds a question until the manual Answer call; the transcript toggle OFF writes nothing to disk; a 1-question mock interview finished with an LLM review.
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

71 tests cover the provider interface, key redaction, transcription chunking/dedupe, overlay state logic, the answer pipeline (mocked LLM), session logging, hotkeys, question detection (rules + LLM fallback + pipeline skip + strictness + toggle), speaker labels, resume/JD context, per-session model picker, Auto Answer, coding answers, languages, the transcript toggle, and the mock interview / question bank.

## Project layout

```
run.py / launcher.py        entry points (GUI / one-file binary)
src/interview_copilot/
  config.py                 settings + key redaction/masking + languages
  providers.py              Gemini / OpenAI / Anthropic / mock + model picker
  transcriber.py            faster-whisper + audio chunking + speaker labels
  audio_capture.py          mic via PortAudio, device listing
  answer.py                 question classification + answer pipeline
  question_detect.py        question vs non-question analysis
  context.py                resume + job-description grounding
  prep.py                   question bank + mock interview mode
  overlay.py                overlay state + PyQt6 window + stealth + Answer btn
  settings_ui.py            settings dialog (keys, model, mic, style, prep)
  hotkeys.py                hotkeys + optional screenshot OCR
  session_log.py            per-session JSONL log (+ transcript toggle)
  app.py                    orchestrator (mic -> Whisper -> LLM -> overlay)
  main.py                   CLI (GUI / --demo-question / --transcribe)
scripts/e2e_run.py          headless end-to-end verification
```

## License

MIT — see `LICENSE`.
