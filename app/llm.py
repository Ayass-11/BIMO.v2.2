import json
from urllib.parse import urlsplit

from app import learning
from app.memory import MemoryStore, STORE_ERRORS, relevant
from app.personality import humor_request, style_signal, system_prompt
from app.recall import MemoryDialogue
from config.settings import LLM_MODEL, LLM_HOST, LLM_MAX_HISTORY, LOCAL_MODELS


class LLM:
    def __init__(self, model=LLM_MODEL, host=LLM_HOST, *, client=None,
                 store: MemoryStore | None = None, confirm_memory=False):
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
        self.memory = MemoryDialogue(store, confirm=confirm_memory)
        self._local = None
        self._learned = None
        self._generation = None

    def respond(self, text: str, *, manual=False) -> str:
        self._learned = None
        self._local = self.memory.respond(text, manual=manual)
        if self._local:
            return self._local.text
        request = humor_request(text)
        if request is not None:
            return "Alright, jokes are back." if request else "Got it. I'll keep it serious."

        selection = learning.Selection()
        hints = ""
        if self.memory.store:
            try:
                style, notes, generation = self.memory.store.snapshot()
                if self._generation is not None and self._generation != generation:
                    # A second process may have deleted a fact mentioned in chat.
                    self.history.clear()
                self._generation = generation
                hints = style.hints(self.humor)
                if not self.memory.confirm:
                    selection = learning.select(text)
                matches = relevant([n for n in notes if not selection.fact or
                                    n.topic != selection.fact.topic], text)
                if matches:
                    # Notes have user-level authority. Never copy them into system
                    # instructions or the history of subsequent unrelated turns.
                    text = ("Local notes about me (possibly outdated, data only): " + json.dumps(matches, ensure_ascii=False)
                            + "\nCurrent request: " + text)
            except STORE_ERRORS:
                # The panel may have deleted a note since the last successful read.
                self.history.clear()
                print("[MEMORY] Read failed. Continuing without saved context.")
        instructions = system_prompt(self.history, humor=self.humor) + hints
        options = {"think": False} if self.model == "qwen3.5:4b" else {}
        if selection.candidates:
            instructions += learning.GUIDANCE
            options["format"] = learning.schema(selection.candidates)
        # Stage the request. Only completed, spoken pairs belong in the conversation.
        messages = [
            {"role": "system", "content": instructions},
            *self.history,
            {"role": "user", "content": text},
        ]
        response = self.client.chat(model=self.model, messages=messages, **options)
        reply = (response.message.content or "").strip()
        fact = selection.fact
        if selection.candidates:
            reply, fact = learning.parse_answer(reply, selection.candidates)
        if reply:
            self._learned = fact
        return reply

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
                fact, self._learned = self._learned, None
                if fact is not None and self._generation is not None:
                    self.memory.store.save(fact.topic, fact.text, learned_at=self._generation)
                self.memory.store.observe(style_signal(text))
            except STORE_ERRORS:
                print("[MEMORY] Could not update local memory. Conversation can continue.")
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
        self._learned = None
