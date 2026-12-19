from collections import deque
from dataclasses import dataclass
from statistics import median
from time import perf_counter

from app.state import BIMOState
from app.turn import Recording


@dataclass(frozen=True)
class Timing:
    """Durations in seconds. Never include audio, prompts or generated content."""

    capture_tail: float
    stt: float
    llm: float
    tts_to_first_play: float
    end_to_first_play: float
    end_to_finish: float

    def report(self):
        fields = " ".join(f"{name}={seconds * 1000:.0f}ms" for name, seconds in vars(self).items())
        print(f"[TIMING] {fields}")


class Controller:
    def __init__(self, stt, llm, tts, *, show_text=False):
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.show_text = show_text
        self.first_turn = None
        self.recent_turns = deque(maxlen=100)
        self.state = BIMOState.IDLE

    def report_latency(self):
        if self.first_turn is None:
            return
        print(f"[TIMING] First successful turn: {1000 * self.first_turn:.0f}ms to first play")
        if self.recent_turns:
            middle = median(self.recent_turns)
            print(f"[TIMING] Next turns (n={len(self.recent_turns)}): "
                  f"median={1000 * middle:.0f}ms to first play")

    def run_once(self, recording: Recording):
        """Return timings for a fully played turn. Failed turns leave history intact."""
        stage = "STT"
        try:
            self.state = BIMOState.TRANSCRIBING
            start = perf_counter()
            text = self.stt.transcribe(recording.audio)
            transcribed = perf_counter()
            if not text or not text.strip():
                self.llm.cancel_proposal()
                print("[BIMO] No speech detected.")
                return None
            if self.show_text:
                print(f"[STT] {text}")

            stage = "LLM"
            self.state = BIMOState.THINKING
            thinking = perf_counter()
            response = self.llm.respond(text, manual=recording.manual)
            generated = perf_counter()
            if not response or not response.strip():
                print("[BIMO] Empty response.")
                return None
            if self.show_text:
                print(f"[LLM] {response}")

            stage = "TTS"
            self.state = BIMOState.SPEAKING
            speaking = perf_counter()
            first_play = self.tts.speak(response)
            finished = perf_counter()
            self.llm.remember_turn(text, response)
            timing = Timing(
                capture_tail=start - recording.ended_at,
                stt=transcribed - start,
                llm=generated - thinking,
                tts_to_first_play=first_play - speaking,
                end_to_first_play=first_play - recording.ended_at,
                end_to_finish=finished - recording.ended_at,
            )
            if self.first_turn is None:
                self.first_turn = timing.end_to_first_play
            else:
                self.recent_turns.append(timing.end_to_first_play)
            timing.report()
            return timing
        except Exception as error:
            # Exception messages from providers can include the original request.
            self.llm.cancel_proposal()
            print(f"[ERROR][{stage}] {type(error).__name__}")
            return None
        finally:
            self.state = BIMOState.IDLE
