"""Microphone capture (sounddevice) and system-audio notes.

Microphone input works on Windows/macOS/Linux through PortAudio. System
audio (hearing the *interviewer's* question from the speakers) needs a
loopback device, which is OS-specific:

* Windows: WASAPI loopback — pick the "loopback" device in settings.
* macOS: needs a virtual device such as BlackHole (not bundled).
* Linux: a PulseAudio/PipeWire monitor source — pick the ``.monitor`` device.

The app always works with the mic alone; loopback is a bonus, never a
requirement. If no audio device exists at all (headless machines), the
recorder reports that instead of crashing.
"""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass

import numpy as np

from .transcriber import SAMPLE_RATE

try:
    import sounddevice as sd
    _SD_AVAILABLE = True
except Exception:  # PortAudio missing, etc.
    sd = None  # type: ignore
    _SD_AVAILABLE = False


@dataclass
class AudioDevice:
    index: int
    name: str
    channels: int
    is_loopback: bool = False


def list_devices() -> list[AudioDevice]:
    """List usable input devices. Empty list when sounddevice is missing."""
    if not _SD_AVAILABLE:
        return []
    try:
        devices = sd.query_devices()
    except Exception:
        return []
    out: list[AudioDevice] = []
    for i, dev in enumerate(devices):
        if dev.get("max_input_channels", 0) > 0:
            name = str(dev.get("name", f"device {i}"))
            out.append(AudioDevice(
                index=i, name=name,
                channels=int(dev["max_input_channels"]),
                is_loopback=("loopback" in name.lower()
                             or name.lower().endswith(".monitor"))))
    return out


def sounddevice_available() -> bool:
    return _SD_AVAILABLE


class MicRecorder:
    """Streams mic audio into a queue of float32 chunks.

    The callback only copies data; transcription happens on the consumer
    thread, so a slow model never drops audio.
    """

    def __init__(self, device: int | None = None,
                 sample_rate: int = SAMPLE_RATE, block_seconds: float = 0.5):
        self.device = device
        self.sample_rate = sample_rate
        self.blocksize = int(sample_rate * block_seconds)
        self.queue: queue.Queue[np.ndarray] = queue.Queue()
        self._stream = None
        self._thread: threading.Thread | None = None
        self.running = False
        self.muted = False
        self.error: str | None = None

    def _callback(self, indata, frames, time_info, status):  # noqa: ANN001, ANN202
        if self.muted:
            return
        self.queue.put(np.array(indata[:, 0], dtype=np.float32))

    def start(self) -> bool:
        if not _SD_AVAILABLE:
            self.error = ("sounddevice/PortAudio is not available — "
                          "microphone capture is disabled on this machine")
            return False
        try:
            self._stream = sd.InputStream(
                device=self.device, channels=1, samplerate=self.sample_rate,
                blocksize=self.blocksize, callback=self._callback)
            self._stream.start()
            self.running = True
            return True
        except Exception as exc:  # noqa: BLE001 - report, don't crash
            self.error = f"Could not open microphone: {exc}"
            return False

    def stop(self) -> None:
        self.running = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def drain(self) -> np.ndarray:
        """Pull everything queued so far into one array."""
        parts = []
        while not self.queue.empty():
            try:
                parts.append(self.queue.get_nowait())
            except queue.Empty:
                break
        if not parts:
            return np.empty(0, dtype=np.float32)
        return np.concatenate(parts)
