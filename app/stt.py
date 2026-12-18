from functools import cached_property

import numpy as np

from config.settings import STT_MODEL_SIZE, STT_DEVICE, STT_COMPUTE_TYPE, STT_LANGUAGE


class STT:
    @cached_property
    def model(self):
        from faster_whisper import WhisperModel

        print("[STT] Loading Whisper model...")
        return WhisperModel(STT_MODEL_SIZE, device=STT_DEVICE, compute_type=STT_COMPUTE_TYPE)

    def transcribe(self, audio: np.ndarray) -> str:
        samples = audio.reshape(-1).astype(np.float32) / 32768.0
        segments, _ = self.model.transcribe(samples, language=STT_LANGUAGE)
        return " ".join(segment.text for segment in segments).strip()
