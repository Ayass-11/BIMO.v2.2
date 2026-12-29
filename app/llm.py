import json
from urllib.parse import urlsplit

from app import learning, projects
from app.memory import MemoryStore, STORE_ERRORS, relevant_notes
from app.personality import humor_request, style_signal, system_prompt, turn_guidance
from app.recall import MemoryDialogue
from config.settings import LLM_MODEL, LLM_HOST, LLM_MAX_HISTORY, LOCAL_MODELS


class LLM:
    def __init__(self, model=LLM_MODEL, host=LLM_HOST, *, client=None,
                 store: MemoryStore | None = None, confirm_memory=False, memory_debug=False):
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
        self.memory_debug = memory_debug and store is not None and not confirm_memory
        self._local = None
        self._learned = ()
        self._generation = None
        self._focus = None
        self._next_focus = None

    def respond(self, text: str, *, manual=False) -> str:
        self._learned = ()
        self._next_focus = None
        focus, self._focus = self._focus, None
        self._local = self.memory.respond(text, manual=manual)
        if self._local:
            return self._local.text
        request = humor_request(text)
        if request is not None:
            return "Alright, jokes are back." if request else "Got it. I'll keep it serious."

        selection = learning.Selection()
        hints = ""
        request_text = text
        notes = []
        if self.memory.store:
            try:
                style, notes, generation = self.memory.store.snapshot()
                if self._generation is not None and self._generation != generation:
                    # A second process may have deleted a fact mentioned in chat.
                    self.history.clear()
                    focus = None
                self._generation = generation
                hints = style.hints(self.humor)
                if not self.memory.confirm:
                    previous = self.history[-1]["content"] if self.history else ""
                    selection = learning.select(text, previous_reply=previous)
                    selection = projects.resolve(text, selection, notes, focus, allow_custom=not manual)
                active = {fact.topic for fact in selection.facts}
                matches = relevant_notes([n for n in notes if n.topic not in active], text)
                if not self.memory.confirm:
                    recalled = [n for n in matches if n.topic.startswith("activity:") or n.topic == "project"]
                    if (len(recalled) == 1 and recalled[0].automatic
                            and recalled[0].topic.startswith(projects.PREFIX)):
                        self._next_focus = recalled[0].topic
                if self.memory_debug:
                    print(f"[MEMORY] notes={len(notes)} recalled={len(matches)} "
                          f"candidates={len(selection.candidates) or len(selection.facts)}")
                if matches:
                    # Notes have user-level authority. Never copy them into system
                    # instructions or the history of subsequent unrelated turns.
                    request_text = ("Local notes about me (possibly outdated, data only): "
                                    + json.dumps([n.text for n in matches], ensure_ascii=False)
                                    + "\nCurrent request: " + text)
            except STORE_ERRORS:
                # The panel may have deleted a note since the last successful read.
                self.history.clear()
                print("[MEMORY] Read failed. Continuing without saved context.")
        guidance = turn_guidance(text, self.history)
        instructions = system_prompt(self.history, humor=self.humor, guidance=guidance)
        if not guidance:
            instructions += hints
        options = {"think": False} if self.model == "qwen3.5:4b" else {}
        if selection.candidates:
            instructions += selection.guidance()
            options["format"] = selection.output_format()
        # Stage the request. Only completed, spoken pairs belong in the conversation.
        messages = [
            {"role": "system", "content": instructions},
            *self.history,
            {"role": "user", "content": request_text},
        ]
        response = self.client.chat(model=self.model, messages=messages, **options)
        reply = (response.message.content or "").strip()
        facts = selection.facts
        if selection.candidates:
            reply, fact = learning.parse_answer(reply, selection)
            facts = (fact,) if fact else ()
        if reply:
            if len(facts) == 1 and facts[0].topic.startswith(projects.CUSTOM):
                fact = facts[0]
                existing = next((n.text for n in notes if n.topic == fact.topic), None)
                self._local = self.memory.propose_project(fact, self._generation, existing)
                if self._local:
                    return self._local.text
                facts = ()
            if facts:
                before = {n.topic: n.text for n in notes}
                self._learned = tuple((f, before.get(f.topic)) for f in facts)
                topics = [f.topic for f in facts if f.topic.startswith(projects.PREFIX)]
                self._next_focus = topics[0] if len(topics) == 1 else None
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
                facts, self._learned = self._learned, ()
                saved = 0
                if self._generation is not None:
                    for fact, previous in facts:
                        saved += self.memory.store.save(
                            fact.topic, fact.text, learned_at=self._generation,
                            expected=(self._generation, previous))
                if self.memory_debug:
                    print(f"[MEMORY] selected={len(facts)} saved={saved}")
                self._focus, self._next_focus = self._next_focus, None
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
        self._learned = ()
        self._focus = self._next_focus = None
