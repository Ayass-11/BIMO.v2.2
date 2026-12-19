"""Bounded, single-utterance segmentation. No device or model initialization here."""

from collections import deque
from dataclasses import dataclass

import numpy as np

from config.settings import (
    AUDIO_CHANNELS,
    AUDIO_MAX_SECONDS,
    AUDIO_SAMPLE_RATE,
    SPEECH_END_SILENCE_MS,
    SPEECH_MIN_VOICED_MS,
    SPEECH_PRE_ROLL_MS,
    SPEECH_START_GAP_MS,
    SPEECH_TAIL_MS,
)

# openWakeWord consumes 80 ms. WebRTC VAD consumes four successive 20 ms frames.
BLOCK_MS = 80
FRAME_MS = 20
BLOCK_SAMPLES = AUDIO_SAMPLE_RATE * BLOCK_MS // 1000
FRAME_SAMPLES = AUDIO_SAMPLE_RATE * FRAME_MS // 1000
MAX_SAMPLES = int(AUDIO_SAMPLE_RATE * AUDIO_MAX_SECONDS)


class CaptureError(Exception):
    """The input is incomplete. Drop it instead of transcribing a partial request."""


@dataclass(frozen=True)
class Recording:
    audio: np.ndarray
    ended_at: float  # perf_counter at estimated end of speech or SPACE release
    manual: bool = False


class TurnBuffer:
    """One detector per recording. Out-of-turn silence never grows the buffer."""

    def __init__(self, vad, *, end_ms=SPEECH_END_SILENCE_MS):
        if AUDIO_SAMPLE_RATE != 16000 or AUDIO_CHANNELS != 1:
            raise ValueError("Wake models require 16 kHz mono input")
        if end_ms < BLOCK_MS or end_ms % FRAME_MS or not 0 <= SPEECH_TAIL_MS <= end_ms:
            raise ValueError("Check the end silence and retained tail durations")
        if any(ms % FRAME_MS or ms < 0 for ms in (SPEECH_PRE_ROLL_MS, SPEECH_TAIL_MS)):
            raise ValueError("Pre-roll and tail must be non-negative multiples of 20 ms")
        if any(ms <= 0 or ms % FRAME_MS for ms in (SPEECH_MIN_VOICED_MS, SPEECH_START_GAP_MS)):
            raise ValueError("Speech onset thresholds must be positive multiples of 20 ms")
        if end_ms + SPEECH_MIN_VOICED_MS + SPEECH_PRE_ROLL_MS >= AUDIO_MAX_SECONDS * 1000:
            raise ValueError("The silence threshold must fit inside the recording limit")
        self.vad = vad
        self.end_ms = end_ms
        self.pre_roll = deque(maxlen=SPEECH_PRE_ROLL_MS // FRAME_MS)
        self.frames = []
        self.voiced_ms = 0
        self.quiet_ms = 0

    def feed(self, block, read_at):
        """Return a recording at the end of a turn, otherwise keep listening."""
        if block.dtype != np.int16 or block.size != BLOCK_SAMPLES:
            raise ValueError("Expected exactly one 80 ms block of mono int16 samples")
        for frame in block.reshape(-1, FRAME_SAMPLES):
            speaking = self.vad.is_speech(frame.tobytes(), AUDIO_SAMPLE_RATE)
            if not self.frames:
                if not speaking:
                    self.pre_roll.append(frame)
                    continue
                self.frames.extend(self.pre_roll)
                self.pre_roll.clear()

            self.frames.append(frame)
            if speaking:
                self.voiced_ms += FRAME_MS
                self.quiet_ms = 0
            else:
                self.quiet_ms += FRAME_MS
                # Do not let separated clicks add up to a request. Keep the
                # pre-roll in case the next word starts in this same block.
                if (self.voiced_ms < SPEECH_MIN_VOICED_MS
                        and self.quiet_ms >= min(SPEECH_START_GAP_MS, self.end_ms)):
                    self.pre_roll.extend(self.frames)
                    self.frames.clear()
                    self.voiced_ms = self.quiet_ms = 0

        # Decide at a block boundary so speech resuming in this block wins.
        if self.quiet_ms >= self.end_ms:
            trim = (self.quiet_ms - SPEECH_TAIL_MS) // FRAME_MS
            keep = len(self.frames) - trim
            audio = np.concatenate(self.frames[:keep])
            return Recording(audio, read_at - self.quiet_ms / 1000)

        if len(self.frames) * FRAME_SAMPLES >= MAX_SAMPLES:
            raise CaptureError("Speech too long. Please repeat in shorter parts.")
        return None
