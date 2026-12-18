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
    args = parser.parse_args()
    from app.wake_word import WakeWord

    wake = WakeWord()
    # Whisper and Kokoro load on first use and stay available across sessions.
    controller = Controller(STT(), LLM(), TTS(), show_text=args.show_text)
    print("[BIMO] Ready.")
    try:
        while True:
            session_loop(wake, controller)
    except KeyboardInterrupt:
        print("[BIMO] Stopped.")
        controller.report_latency()


if __name__ == "__main__":
    main()
