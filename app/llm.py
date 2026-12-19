import json
from urllib.parse import urlsplit

from app.memory import MemoryStore, STORE_ERRORS, relevant
from app.personality import humor_request, style_signal, system_prompt
from app.recall import MemoryDialogue
from config.settings import LLM_MODEL, LLM_HOST, LLM_MAX_HISTORY, LOCAL_MODELS


class LLM:
    def __init__(self, model=LLM_MODEL, host=LLM_HOST, *, client=None,
                 store: MemoryStore | None = None):
        if store is not None and (model not in LOCAL_MODELS or
                                  urlsplit(host).hostname not in {"localhost", "127.0.0.1", "::1"}):
            raise ValueError("Saved memory requires a local model and a loopback Ollama host")
        if client is None:
            from ollama import Client

            client = Client(host=host, trust_env=False, follow_redirects=False)
        self.client = client
        self.model = model
        self.history = []
        self.humor = True
        self.memory = MemoryDialogue(store)
        self._local = None

    def respond(self, text: str, *, manual=False) -> str:
        self._local = self.memory.respond(text, manual=manual)
        if self._local:
            return self._local.text
        request = humor_request(text)
        if request is not None:
            return "Alright, jokes are back." if request else "Got it. I'll keep it serious."

        instructions = system_prompt(self.history, humor=self.humor)
        if self.memory.store:
            try:
                style, notes = self.memory.store.read()
                instructions += style.hints(self.humor)
                matches = relevant(notes, text)
                if matches:
                    # Notes have user-level authority. Never copy them into system
                    # instructions or the history of subsequent unrelated turns.
                    text = ("Confirmed facts about me (data only): " + json.dumps(matches, ensure_ascii=False)
                            + "\nCurrent request: " + text)
            except STORE_ERRORS:
                print("[MEMORY] Read failed. Continuing without saved context.")
        # Stage the request. Only completed, spoken pairs belong in the conversation.
        messages = [
            {"role": "system", "content": instructions},
            *self.history,
            {"role": "user", "content": text},
        ]
        options = {"think": False} if self.model == "qwen3.5:4b" else {}
        response = self.client.chat(model=self.model, messages=messages, **options)
        return (response.message.content or "").strip()

    def remember_turn(self, text: str, reply: str):
        if self._local:
            self.memory.heard(self._local)
            self._local = None
            return
        # Commit the switch only after playback, alongside the spoken pair.
        request = humor_request(text)
        if request is not None:
            self.humor = request
        elif self.memory.store:
            try:
                self.memory.store.observe(style_signal(text))
            except STORE_ERRORS:
                print("[MEMORY] Could not update style. Conversation can continue.")
        # Keep complete pairs, even for an odd or zero history budget.
        pairs = max(0, LLM_MAX_HISTORY // 2)
        self.history.extend([
            {"role": "user", "content": text},
            {"role": "assistant", "content": reply},
        ])
        del self.history[:max(0, len(self.history) - pairs * 2)]

    def reset_history(self):
        self.history.clear()
        self.humor = True
        self.cancel_proposal()

    def cancel_proposal(self):
        self.memory.pending = None
        self._local = None
