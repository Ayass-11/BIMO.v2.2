import argparse

from app.controller import Controller
from app.llm import LLM
from app.session import session_loop
from app.stt import STT
from app.tts import TTS


def main():
    parser = argparse.ArgumentParser(description="Run BIMO locally.")
    parser.add_argument("--show-text", action="store_true",
                        help="Print transcripts and responses to this terminal.")
    parser.add_argument("--warmup", action="store_true",
                        help="Load Whisper and play a Kokoro sound check before listening.")
    args = parser.parse_args()
    from app.wake_word import WakeWord

    wake = WakeWord()
    stt, tts = STT(), TTS()
    controller = Controller(stt, LLM(), tts, show_text=args.show_text)
    if args.warmup:
        # Use the same instances as the conversation. No microphone or user text yet.
        _ = stt.model
        tts.speak("Sound check. Bimo is ready.")
    print("[BIMO] Ready.")
    try:
        while True:
            session_loop(wake, controller)
    except KeyboardInterrupt:
        print("[BIMO] Stopped.")
        controller.report_latency()


if __name__ == "__main__":
    main()
