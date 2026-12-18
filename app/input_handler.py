"""Own the input stream until a complete manual or hands-free turn is ready."""

from time import perf_counter

import numpy as np

from app.turn import BLOCK_SAMPLES, MAX_SAMPLES, CaptureError, Recording, TurnBuffer
from config.settings import AUDIO_CHANNELS, AUDIO_MIN_SECONDS, AUDIO_SAMPLE_RATE


def read_block(stream):
    block, overflowed = stream.read(BLOCK_SAMPLES)
    read_at = perf_counter()
    if overflowed:
        raise CaptureError("Microphone overflow. Dropping incomplete input.")
    return block.reshape(-1), read_at


class PushToTalk:
    """Use one listener for both edges, including a release during stream.read()."""

    def __init__(self, space_key):
        self.space = space_key
        self.pressed_at = None
        self.released_at = None

    def on_press(self, key):
        if key == self.space and self.pressed_at is None:
            self.pressed_at = perf_counter()

    def on_release(self, key):
        if key == self.space and self.pressed_at is not None and self.released_at is None:
            self.released_at = perf_counter()

    def record(self, stream, block, read_at):
        chunks = []
        total = 0
        while True:
            # Estimate the press boundaries using the read timestamp.
            start = max(0, len(block) - round((read_at - self.pressed_at) * AUDIO_SAMPLE_RATE))
            released = self.released_at
            end = len(block)
            if released is not None and released <= read_at:
                end = max(0, end - round((read_at - released) * AUDIO_SAMPLE_RATE))
            part = block[start:end]
            total += len(part)
            if total > MAX_SAMPLES:
                raise CaptureError("SPACE held too long. Please repeat in shorter parts.")
            chunks.append(part)
            if released is not None and released <= read_at:
                if total < AUDIO_MIN_SECONDS * AUDIO_SAMPLE_RATE:
                    raise CaptureError("Too short.")
                return Recording(np.concatenate(chunks), released, manual=True)
            block, read_at = read_block(stream)


def wait_for_trigger(stream, wake, keyboard):
    print("[BIMO] Say 'Hey BIMO' or hold SPACE.")
    ptt = PushToTalk(keyboard.Key.space)
    with keyboard.Listener(on_press=ptt.on_press, on_release=ptt.on_release):
        while True:
            block, read_at = read_block(stream)
            if ptt.pressed_at is not None:
                return ptt.record(stream, block, read_at)
            if wake.process(block):
                return None


def record_speech(stream, wake, vad):
    print("[BIMO] Listening. Say 'Bye BIMO' to end.")
    turn = TurnBuffer(vad)
    while True:
        block, read_at = read_block(stream)
        if wake.detect_bye(block):
            return None
        recording = turn.feed(block, read_at)
        if recording is not None:
            return recording


def listen(wake, *, in_session):
    """None means Bye. Reuse the wake stream so we never sleep through the request."""
    import sounddevice as sd
    import webrtcvad
    from pynput import keyboard

    with sd.InputStream(samplerate=AUDIO_SAMPLE_RATE, channels=AUDIO_CHANNELS,
                        dtype="int16") as stream:
        if not in_session:
            manual = wait_for_trigger(stream, wake, keyboard)
            if manual is not None:
                return manual
        return record_speech(stream, wake, webrtcvad.Vad(1))
