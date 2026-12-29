"""Try real local Ollama conversations with synthetic examples and an isolated profile."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from app.llm import LLM
from app.memory import MemoryStore
from config.settings import LLM_MODEL, LOCAL_MODELS


def exercise(model, *, client=None):
    """Return failing checks. Never read the user's profile or open the microphone."""
    failures = []

    def check(label, condition):
        print(f"[{'OK' if condition else 'CHECK'}] {label}")
        if not condition:
            failures.append(label)

    with TemporaryDirectory(prefix="bimo-check-") as tmp:
        path = Path(tmp) / "memory.sqlite3"

        def session():
            return LLM(model=model, client=client, store=MemoryStore(path))

        def say(line):
            reply = bot.respond(line)
            if not reply:
                raise RuntimeError("Empty answer")
            print(f"\n> {line}\n{reply}")
            # In the voice loop this happens only after successful playback.
            bot.remember_turn(line, reply)
            return reply.casefold()

        def notes():
            return MemoryStore(path).read()[1]

        bot = session()
        say("I'm thinking of making a cooking game with my friends.")
        check("Tentative idea", [n.source for n in notes()] == ["Fikir"])
        bot = session()
        reply = say("What was that game idea I mentioned?")
        check("New session mentions cooking", any(word in reply for word in ("cook", "chef", "kitchen")))
        say("We started building it in Godot.")
        say("We've switched from Godot to Unity for the cooking game.")
        check("One active project, updated engine",
              [n.text for n in notes()] == ["I'm working on a cooking game using Unity"])
        say("We put it on hold.")
        check("Project paused", [n.source for n in notes()] == ["Beklemede"])
        bot = session()
        reply = say("Which project did I put on hold?")
        check("Paused project recalled", any(word in reply for word in ("cook", "chef", "kitchen")))
        say("My puzzle game has taken over my evenings. I'm designing every level myself.")
        check("Indirect description recognized",
              any(n.source == "Çalışma" and "puzzle game" in n.text for n in notes()))
        say("I'm building a weather station.")
        check("New wording needs consent", bot.memory.pending is not None)
        say("No thanks.")
        check("Declined topic absent", not any("weather station" in n.text for n in notes()))
        print("\nRead these replies to judge the tone separately.")
        say("That was funny!")
        say("I had a rough day. I just need you to listen.")
        say("Be honest, should I start a third project this week?")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=LOCAL_MODELS, default=LLM_MODEL)
    args = parser.parse_args()
    print(f"{args.model} | Local text only, temporary profile, no audio.")
    try:
        failures = exercise(args.model)
    except Exception as error:
        print(f"{type(error).__name__}. Check the Python environment, local Ollama and installed model.")
        return 2
    print(f"\nChecks to review: {len(failures)}. Reply checks use keywords, so read the examples too.")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
