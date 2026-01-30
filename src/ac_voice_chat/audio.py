from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Optional

import numpy as np
import sounddevice as sd


@dataclass
class RecordingResult:
    audio: np.ndarray
    duration: float
    status: str | None


def resample_audio(audio: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate or audio.size == 0:
        return audio
    duration = len(audio) / float(source_rate)
    target_length = int(duration * target_rate)
    if target_length <= 1:
        return audio
    x_old = np.linspace(0, duration, num=len(audio), endpoint=False)
    x_new = np.linspace(0, duration, num=target_length, endpoint=False)
    resampled = np.interp(x_new, x_old, audio).astype(np.float32)
    return resampled


class AudioRecorder:
    def __init__(self, sample_rate: int, channels: int, device: str | int | None, max_seconds: float):
        self.sample_rate = sample_rate
        self.channels = channels
        self.device = device
        self.max_seconds = max_seconds
        self._recording = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._result: RecordingResult | None = None

    def start(self) -> None:
        if self._recording.is_set():
            return
        self._recording.set()
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()

    def stop(self) -> RecordingResult | None:
        if not self._recording.is_set():
            return None
        self._recording.clear()
        if self._thread:
            self._thread.join()
        return self._result

    def _record_loop(self) -> None:
        frames: list[np.ndarray] = []
        status_text: str | None = None
        start_time = time.monotonic()

        def callback(indata, frames_count, time_info, status):
            nonlocal status_text
            if status:
                status_text = str(status)
            frames.append(indata.copy())

        with sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            device=self.device,
            callback=callback,
        ):
            while self._recording.is_set():
                if time.monotonic() - start_time >= self.max_seconds:
                    self._recording.clear()
                    break
                time.sleep(0.05)

        if frames:
            audio = np.concatenate(frames, axis=0)
        else:
            audio = np.zeros((0, self.channels), dtype=np.float32)

        if self.channels > 1:
            audio = audio.mean(axis=1)
        else:
            audio = audio.reshape(-1)

        duration = len(audio) / float(self.sample_rate) if self.sample_rate else 0.0
        self._result = RecordingResult(audio=audio, duration=duration, status=status_text)
