from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
from faster_whisper import WhisperModel


@dataclass
class TranscriptResult:
    text: str
    language: str | None
    duration: float


class SpeechToText:
    def __init__(
        self,
        model_size: str,
        device: str,
        compute_type: str,
        beam_size: int,
        vad_filter: bool,
    ):
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)
        self.beam_size = beam_size
        self.vad_filter = vad_filter

    def transcribe(self, audio: np.ndarray, sample_rate: int, language: str | None) -> TranscriptResult:
        if audio.size == 0:
            return TranscriptResult(text="", language=language, duration=0.0)

        segments, info = self.model.transcribe(
            audio,
            beam_size=self.beam_size,
            language=language,
            vad_filter=self.vad_filter,
        )

        text = _join_segments(segments)
        duration = len(audio) / float(sample_rate) if sample_rate else 0.0
        return TranscriptResult(text=text, language=info.language if info else language, duration=duration)


def _join_segments(segments: Iterable) -> str:
    parts = []
    for segment in segments:
        cleaned = segment.text.strip()
        if cleaned:
            parts.append(cleaned)
    return " ".join(parts).strip()
