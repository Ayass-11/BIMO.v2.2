from app.personality import humor_request, system_prompt
from config.settings import LLM_MODEL, LLM_HOST, LLM_MAX_HISTORY


class LLM:
    def __init__(self, model=LLM_MODEL, host=LLM_HOST, *, client=None):
        if client is None:
            from ollama import Client

            client = Client(host=host)
        self.client = client
        self.model = model
        self.history = []
        self.humor = True

    def respond(self, text: str) -> str:
        request = humor_request(text)
        if request is not None:
            return "Alright, jokes are back." if request else "Got it. I'll keep it serious."

        # Stage the request. Only completed, spoken pairs belong in the conversation.
        messages = [
            {"role": "system", "content": system_prompt(self.history, humor=self.humor)},
            *self.history,
            {"role": "user", "content": text},
        ]
        response = self.client.chat(model=self.model, messages=messages)
        return (response.message.content or "").strip()

    def remember_turn(self, text: str, reply: str):
        # Commit the switch only after playback, alongside the spoken pair.
        request = humor_request(text)
        if request is not None:
            self.humor = request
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
