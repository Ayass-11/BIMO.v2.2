import argparse

from app.controller import Controller
from app.llm import LLM
from app.memory import MemoryStore, STORE_ERRORS
from app.session import session_loop
from app.stt import STT
from app.tts import TTS
from config.settings import LLM_MODEL, LOCAL_MODELS


def manage_memory(args, store):
    if args.review:
        from app.review import review

        review(store)
    elif args.memories:
        style, notes = store.read()
        print(f"Local notes ({len(notes)})")
        for note in notes:
            source = "auto" if note.automatic else "approved"
            print(f"  {note.id}  [{source}] {note.text}")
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
    parser.add_argument("--memory-debug", action="store_true",
                        help="Show automatic memory counts without printing conversation text.")
    parser.add_argument("--warmup", action="store_true",
                        help="Load Whisper and play a Kokoro sound check before listening.")
    parser.add_argument("--model", choices=LOCAL_MODELS, default=LLM_MODEL,
                        help="Select an installed local Ollama model for this run.")
    memory = parser.add_mutually_exclusive_group()
    memory.add_argument("--private", action="store_true",
                        help="Skip all saved memory reads and writes for this run.")
    memory.add_argument("--confirm-memory", action="store_true",
                        help="Use spoken confirmation instead of automatic note selection.")
    memory.add_argument("--review", action="store_true",
                        help="Review and remove notes in a live local terminal panel.")
    memory.add_argument("--memories", action="store_true", help="List saved notes and style scores.")
    memory.add_argument("--forget", type=int, metavar="ID", help="Remove one note by ID.")
    memory.add_argument("--reset-style", action="store_true", help="Reset learned style scores.")
    memory.add_argument("--clear-memory", action="store_true", help="Remove all notes and style after confirmation.")
    args = parser.parse_args()
    store = None if args.private else MemoryStore()
    if args.review or args.memories or args.forget is not None or args.reset_style or args.clear_memory:
        try:
            manage_memory(args, store)
        except STORE_ERRORS:
            parser.error("Could not access the private BIMO memory database.")
        return

    from app.wake_word import WakeWord

    wake = WakeWord()
    stt, tts = STT(), TTS()
    llm = LLM(model=args.model, store=store, confirm_memory=args.confirm_memory,
              memory_debug=args.memory_debug)
    controller = Controller(stt, llm, tts, show_text=args.show_text)
    mode = "off" if args.private else "confirm" if args.confirm_memory else "auto"
    print(f"[BIMO] Model: {args.model} | Memory: {mode}")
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
