"""Offline stress test for false starts and missed short replies, using synthetic PCM."""

import sys

import numpy as np
import webrtcvad

from app.turn import BLOCK_SAMPLES, TurnBuffer
from config.settings import AUDIO_SAMPLE_RATE
from tools.compare_turns import synthesize


def noises():
    rng = np.random.default_rng(102)
    # Short bursts at different offsets, then pairs with sub-endpoint pauses.
    for duration in (1, 5, 10, 20, 30, 40, 60, 80, 100):
        for level in (120, 500, 1500, 6500):
            for start in (0, 4500, 8000, 24200):
                burst = rng.normal(size=duration * AUDIO_SAMPLE_RATE // 1000) * level
                click = np.clip(burst, -32000, 32000).astype(np.int16)
                yield np.pad(click, (start, 0))
                if not start and 5 <= duration <= 30:
                    for gap in (240, 360, 500):
                        pause = np.zeros(gap * AUDIO_SAMPLE_RATE // 1000, np.int16)
                        yield np.concatenate((click, pause, click))
    # Fresh VAD instances can flag even steady background noise at startup.
    count = 3 * AUDIO_SAMPLE_RATE
    for level in (10, 40, 100, 200, 500):
        for _ in range(8):
            yield (rng.normal(size=count) * level).astype(np.int16)
    time = np.arange(count) / AUDIO_SAMPLE_RATE
    for level in (100, 250, 500):
        for hz in (50, 100, 200, 350, 500):
            tone = np.sin(2 * np.pi * hz * time) * level
            yield (tone + rng.normal(size=count) * 30).astype(np.int16)


def replies():
    for text in ("yes", "no", "go", "stop", "okay", "four", "hi", "hey", "who",
                 "thank you", "what is two plus two"):
        for voice in ("kal16", "slt", "awb", "rms"):
            speech = synthesize(voice, text)
            for scale in (1, 0.25, 0.075):
                for delay in (0, 160, AUDIO_SAMPLE_RATE, AUDIO_SAMPLE_RATE + 160):
                    yield np.pad((speech * scale).astype(np.int16), (delay, 0))


def turn_count(samples):
    data = np.pad(samples, (0, AUDIO_SAMPLE_RATE * 2))
    turn = TurnBuffer(webrtcvad.Vad(1))
    count = 0
    for end in range(BLOCK_SAMPLES, len(data) + 1, BLOCK_SAMPLES):
        if turn.feed(data[end - BLOCK_SAMPLES:end], end / AUDIO_SAMPLE_RATE) is not None:
            count += 1
            turn = TurnBuffer(webrtcvad.Vad(1))
    return count


def main():
    noise = [turn_count(x) for x in noises()]
    speech = [turn_count(x) for x in replies()]
    print(f"Noise clips triggering a turn: {len(noise) - noise.count(0)}/{len(noise)}")
    print(f"Replies yielding exactly one turn: {speech.count(1)}/{len(speech)}")
    return int(any(noise) or any(count != 1 for count in speech))


if __name__ == "__main__":
    sys.exit(main())
