from functools import cached_property
from time import perf_counter

from config.settings import TTS_LANG, TTS_VOICE, TTS_SPEED, TTS_SAMPLE_RATE


class TTS:
    def __init__(self):
        self.is_speaking = False

    @cached_property
    def pipeline(self):
        from kokoro import KPipeline

        print("[TTS] Loading Kokoro pipeline...")
        return KPipeline(lang_code=TTS_LANG, repo_id="hexgrad/Kokoro-82M")

    def speak(self, text: str) -> float:
        """Block through playback and return when the first play request succeeded."""
        import sounddevice as sd

        first_play_at = None
        self.is_speaking = True
        try:
            for _, _, audio in self.pipeline(text, voice=TTS_VOICE, speed=TTS_SPEED):
                if audio is None or len(audio) == 0:
                    continue
                if hasattr(audio, "detach"):
                    audio = audio.detach().cpu().numpy()
                sd.play(audio, samplerate=TTS_SAMPLE_RATE, blocking=False)
                if first_play_at is None:
                    # Device buffering can still delay the physical sound.
                    first_play_at = perf_counter()
                sd.wait()
            if first_play_at is None:
                raise RuntimeError("TTS produced no audio")
            return first_play_at
        finally:
            self.is_speaking = False
