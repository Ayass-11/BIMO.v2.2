"""Compare installed Ollama models with fixed English prompts. No audio or local profile."""

from statistics import median
from time import perf_counter

from app.llm import LLM
from config.settings import LOCAL_MODELS


PROMPTS = (
    "I spent two hours debugging a typo. Go on, make fun of me a little.",
    "Actually, I'm tired. Can we skip the jokes for now?",
    "Why would a Python thread need join? Give me one short example.",
    "Do you remember which mistake cost me two hours?",
)


def compare(model):
    llm = LLM(model=model)
    # Warm each model separately, outside the timed conversation.
    llm.respond("Say hello in one word.")
    times = []
    for prompt in PROMPTS:
        start = perf_counter()
        answer = llm.respond(prompt)
        elapsed = (perf_counter() - start) * 1000
        if not answer:
            raise RuntimeError("Empty response")
        llm.remember_turn(prompt, answer)
        print(f"\n> {prompt}\n{answer}  ({elapsed:.0f} ms)")
        times.append(elapsed)
    print(f"\n{model} median time to complete reply: {median(times):.0f} ms")


def main():
    failed = False
    for model in LOCAL_MODELS:
        print(f"\n--- {model} ---")
        try:
            compare(model)
        except Exception as error:
            failed = True
            print(f"{type(error).__name__}. Check that Ollama is running and {model} is installed.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
