"""Local transcription with faster-whisper + audio chunking.

Audio from the mic is accumulated into short chunks (default 4 seconds, cut
early on ~0.8 s of silence) and each chunk is transcribed locally — no audio
ever leaves the machine. The model is downloaded once from Hugging Face
(``tiny`` is ~75 MB, ``base`` ~145 MB) and cached under ~/.cache.
"""

from __future__ import annotations

import math
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000


@dataclass
class TranscriptSegment:
    text: str
    start: float = 0.0
    end: float = 0.0
    # Who was speaking, by audio source: "Interviewer" (system-audio /
    # loopback device) or "You" (microphone). Empty when unknown.
    speaker: str = ""


def chunk_audio(samples: np.ndarray, sample_rate: int = SAMPLE_RATE,
                chunk_seconds: float = 4.0,
                silence_seconds: float = 0.8,
                silence_threshold: float = 0.01) -> list[np.ndarray]:
    """Split raw mono audio into chunks, cutting early on silence.

    Pure function (no model needed) so it is easy to test. A chunk is cut
    when it reaches ``chunk_seconds`` or after ``silence_seconds`` of audio
    quieter than ``silence_threshold`` once at least 1 second has passed.
    """
    if samples.size == 0:
        return []
    chunk_len = int(chunk_seconds * sample_rate)
    silence_len = int(silence_seconds * sample_rate)
    chunks: list[np.ndarray] = []
    start = 0
    quiet = 0
    for i, value in enumerate(samples):
        if abs(float(value)) < silence_threshold:
            quiet += 1
        else:
            quiet = 0
        reached_max = (i - start + 1) >= chunk_len
        hit_silence = quiet >= silence_len and (i - start + 1) >= sample_rate
        if reached_max or hit_silence:
            chunks.append(samples[start:i + 1])
            start = i + 1
            quiet = 0
    if start < len(samples):
        chunks.append(samples[start:])
    return chunks


def dedupe_text(previous: str, new: str) -> str:
    """Drop the part of ``new`` that repeats the tail of ``previous``.

    Whisper re-transcribes a little overlap between chunks; without this the
    same words show up twice in the overlay.
    """
    if not previous or not new:
        return new
    prev_words = previous.split()
    new_words = new.split()
    for overlap in range(min(len(prev_words), len(new_words)), 0, -1):
        if prev_words[-overlap:] == new_words[:overlap]:
            return " ".join(new_words[overlap:])
    return new


def load_wav_mono(path: str | Path, target_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Load a WAV file as mono float32 audio at ``target_rate``.

    Only 16-bit PCM WAV is supported; anything else raises ValueError.
    Resampling is a simple linear interpolation (good enough for a demo file).
    """
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise ValueError("Only 16-bit PCM WAV files are supported")
        channels = wav.getnchannels()
        rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != target_rate:
        positions = np.linspace(0, len(audio) - 1,
                                int(len(audio) * target_rate / rate))
        audio = np.interp(positions, np.arange(len(audio)), audio).astype(np.float32)
    return audio


class WhisperTranscriber:
    """Lazy wrapper around faster-whisper. The model loads on first use."""

    def __init__(self, model_size: str = "tiny", language: str = "en",
                 device: str = "cpu", compute_type: str = "int8"):
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type
        self._model = None
        self.loaded = False

    def load(self) -> None:
        if self._model is not None:
            return
        from faster_whisper import WhisperModel
        self._model = WhisperModel(self.model_size, device=self.device,
                                   compute_type=self.compute_type)
        self.loaded = True

    def transcribe_chunk(self, samples: np.ndarray) -> list[TranscriptSegment]:
        """Transcribe one audio chunk; returns segments with timestamps."""
        self.load()
        segments, _info = self._model.transcribe(
            samples, language=self.language, beam_size=1, vad_filter=True)
        return [TranscriptSegment(text=s.text.strip(), start=s.start, end=s.end)
                for s in segments if s.text.strip()]

    def transcribe_file(self, path: str | Path) -> str:
        """Transcribe a whole WAV file; returns the joined text.

        The file is decoded with the stdlib ``wave`` module and passed to
        Whisper as a numpy array, so no ffmpeg/PyAV is needed for WAV input.
        """
        self.load()
        audio = load_wav_mono(path)
        segments, _info = self._model.transcribe(
            audio, language=self.language, beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments if s.text.strip())

    @property
    def model(self):
        return self._model


@dataclass
class TranscriptBuffer:
    """Keeps the running transcript and merges new chunks without repeats."""

    text: str = ""
    segments: list[TranscriptSegment] = field(default_factory=list)

    def add(self, new_segments: list[TranscriptSegment],
            speaker: str = "") -> str:
        fresh = []
        for seg in new_segments:
            piece = dedupe_text(self.text, seg.text)
            if piece:
                fresh.append(piece)
                self.segments.append(TranscriptSegment(
                    piece, seg.start, seg.end,
                    speaker or seg.speaker))
        if fresh:
            self.text = (self.text + " " + " ".join(fresh)).strip()
        return self.text

    def labelled_text(self) -> str:
        """Transcript with speaker labels, e.g. 'Interviewer: ...'."""
        lines = []
        for seg in self.segments:
            label = seg.speaker or "Unknown"
            lines.append(f"{label}: {seg.text}")
        return "\n".join(lines)

    def clear(self) -> None:
        self.text = ""
        self.segments.clear()
