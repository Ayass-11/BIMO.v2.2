import argparse

from app.controller import Controller
from app.llm import LLM
from app.memory import MemoryStore, STORE_ERRORS
from app.session import session_loop
from app.stt import STT
from app.tts import TTS
from config.settings import LLM_MODEL, LOCAL_MODELS


def manage_memory(args, store):
    if args.memories:
        style, notes = store.read()
        print(f"Local notes ({len(notes)})")
        for note in notes:
            print(f"  {note.id}  {note.text}")
        print(f"Style (-8 to 8): brevity={style.brevity}, casual={style.casual}, humor={style.humor}")
    elif args.forget is not None:
        print("Note removed." if store.forget(args.forget) else "No such note.")
    elif args.reset_style:
        store.reset_style()
        print("Style reset. Saved notes kept.")
    elif args.clear_memory:
        if input("Type DELETE to remove all notes and style preferences: ").strip() == "DELETE":
            store.clear()
            print("Local memory cleared.")
        else:
            print("Canceled.")


def main():
    parser = argparse.ArgumentParser(description="Run BIMO locally.")
    parser.add_argument("--show-text", action="store_true",
                        help="Print transcripts and responses to this terminal.")
    parser.add_argument("--warmup", action="store_true",
                        help="Load Whisper and play a Kokoro sound check before listening.")
    parser.add_argument("--model", choices=LOCAL_MODELS, default=LLM_MODEL,
                        help="Select an installed local Ollama model for this run.")
    memory = parser.add_mutually_exclusive_group()
    memory.add_argument("--private", action="store_true",
                        help="Skip all saved memory reads and writes for this run.")
    memory.add_argument("--memories", action="store_true", help="List saved notes and style scores.")
    memory.add_argument("--forget", type=int, metavar="ID", help="Remove one note by ID.")
    memory.add_argument("--reset-style", action="store_true", help="Reset learned style scores.")
    memory.add_argument("--clear-memory", action="store_true", help="Remove all notes and style after confirmation.")
    args = parser.parse_args()
    store = None if args.private else MemoryStore()
    if args.memories or args.forget is not None or args.reset_style or args.clear_memory:
        try:
            manage_memory(args, store)
        except STORE_ERRORS:
            parser.error("Could not access the private BIMO memory database.")
        return

    from app.wake_word import WakeWord

    wake = WakeWord()
    stt, tts = STT(), TTS()
    controller = Controller(stt, LLM(model=args.model, store=store), tts, show_text=args.show_text)
    print(f"[BIMO] Model: {args.model} | Memory: {'local' if store else 'off'}")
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
