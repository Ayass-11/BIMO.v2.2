"""Memory management requests and optional confirmation-only mode."""

from dataclasses import dataclass
import re
from time import monotonic

from app.memory import MAX_CHARS, STORE_ERRORS, MemoryStore


@dataclass(frozen=True)
class Proposal:
    topic: str
    text: str
    approval: tuple[int, str | None] | None = None


@dataclass(frozen=True)
class LocalReply:
    text: str
    proposal: Proposal | None = None


_PREFIX = re.compile(r"^(?:hey[ ,]+)?bimo[ ,]+", re.I)
_REMEMBER = re.compile(r"^(?:please )?remember\b(?: that\b)?[ ,:]*(.*)$", re.I)
_SECRET = re.compile(
    r"\b(?:password|passcode|pin|secret|token|api key|private key|seed phrase|"
    r"credit card|social security|bank account|address|phone number)\b|@|\d{6}", re.I)
_APPROVE = {"save it", "yes save it", "yes remember it", "please save it"}
_NATURAL_YES = {"yes", "yes please", "yes remember it", "yes save it"}
_DECLINE = {"cancel", "no", "no thanks", "don't save it", "do not save it", "forget it"}
_CONFIRM_SECONDS = 60


def _proposal(text: str, explicit: bool) -> Proposal | None:
    # Only a small set of short, standalone introductions trigger unsolicited offers.
    if re.fullmatch(r"(?:my name is|call me) [\w'-]+(?: [\w'-]+){0,2}", text, re.I):
        return Proposal("name", text)
    favorite = re.fullmatch(r"my favou?rite ([\w -]{1,30}?) is (.{1,60})", text, re.I)
    if favorite:
        return Proposal("favorite:" + favorite[1].casefold(), text)
    if re.fullmatch(r"(?:my project is|i(?: am|'m) working on) .{1,50}", text, re.I):
        return Proposal("project", text)
    if explicit:
        return Proposal("note:" + text.casefold(), text)
    return None


class MemoryDialogue:
    def __init__(self, store: MemoryStore | None, *, confirm=False):
        self.store = store
        self.confirm = confirm
        self.pending = None

    def heard(self, reply: LocalReply):
        # Never arm a confirmation that failed to play.
        if reply.proposal:
            self.pending = (reply.proposal, monotonic() + _CONFIRM_SECONDS)

    def propose_project(self, fact, generation, existing):
        """Ask a single, unambiguous question in the speaker's current session."""
        if existing == fact.text:
            return None
        offer = "Should I update my note to say" if existing else "Should I remember that"
        detail = fact.text.replace("I'm ", "you're ", 1) if fact.text.startswith("I'm ") else "you " + fact.text[2:]
        return LocalReply(f"{offer} {detail}?", Proposal(fact.topic, fact.text, (generation, existing)))

    def respond(self, text: str, *, manual: bool) -> LocalReply | None:
        pending, self.pending = self.pending, None
        line = _PREFIX.sub("", " ".join(text.split())).replace("’", "'")
        command = re.sub(r"[,!.?]+", "", line).strip().casefold()
        natural = pending and pending[0].approval is not None
        if (self.confirm and command in _APPROVE) or (
                natural and command in _NATURAL_YES and "?" not in line):
            if not pending or manual or monotonic() > pending[1] or not self.store:
                return LocalReply("There's no pending memory. Nothing was saved.")
            note = pending[0]
            try:
                if not self.store.save(note.topic, note.text, expected=note.approval):
                    if natural:
                        return LocalReply("I couldn't update that note. You can check the memory panel.")
                    return LocalReply("My memory is full. Remove a note first.")
            except STORE_ERRORS:
                return LocalReply("I couldn't save that on this computer.")
            return LocalReply("Got it." if natural else "Saved on this computer.")
        if pending and command in _DECLINE:
            return LocalReply("Okay, I didn't save it.")
        if command in {"what do you remember about me", "show my memories",
                       "forget everything", "clear my memory", "delete my memories"} or (
                command.startswith(("forget my ", "forget that ", "delete memory "))):
            if not self.store:
                return LocalReply("Private mode is on. I can't access saved notes.")
            return LocalReply("You can review and delete notes in the local memory panel.")

        match = _REMEMBER.fullmatch(line)
        if match and re.match(r"(when|how|what|where|who|why)\b", match[1], re.I):
            return None
        if match and not self.store:
            return LocalReply("Private mode is on. I won't save that.")
        if not self.store:
            return None
        if not self.confirm:
            # Automatic mode never interrupts a conversation for a memory prompt.
            return None
        if not match and (manual or line.endswith("?") or re.search(r"[!?;]|\. ", line)):
            return None
        value = (match[1] if match else line).strip().rstrip(".!").strip()
        if not value or len(value) > MAX_CHARS or not value.isprintable() or "<|" in value:
            return LocalReply("Please give me one short fact to remember.") if match else None
        proposal = _proposal(value, bool(match))
        if not proposal:
            return None
        if _SECRET.search(value):
            return LocalReply("Let's keep sensitive details out of my memory.") if match else None
        if manual:
            return LocalReply("Use Hey Bimo so I can ask before I save that.")
        try:
            _, notes = self.store.read()
        except STORE_ERRORS:
            return LocalReply("I can't access my local memory right now.") if match else None
        for note in notes:
            if note.topic == proposal.topic:
                if note.text.casefold() == value.casefold():
                    return LocalReply("I already have that note.") if match else None
                return LocalReply(f'Replace my previous note with "{value}"? '
                                  'Say save it or cancel.', proposal)
        return LocalReply(f'I heard "{value}". Should I remember that? '
                          'Say save it or cancel.', proposal)
