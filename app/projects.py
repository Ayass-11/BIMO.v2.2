"""Resolve a project across turns without giving the model write access.

Automatic labels come from activities. Other phrases require spoken consent.
The model can choose a phase, never a row ID, a title or a transcript.
"""

import re

from app.activities import matches_label, project_label, project_tool, single_subject
from app.learning import Fact, PROJECT_PHRASES, Selection, learning_line, project_phase


PREFIX = "activity:build:"
CUSTOM = "activity:custom:"
_SPEAKER = r"^(?:i(?:'m|'ve| am| have)?|we(?:'re|'ve| are| have)?) (?:finally |just |actually |now )*"
_CHANGES = {
    "idea": r"(?:thinking (?:of|about)|considering|toying with the idea of) "
            r"(?:building|making|creating|developing|designing|writing|starting|working on) ",
    "paused": r"(?:paused|shelved|putting .+ on hold|put .+ on hold|taking a break from)\b",
    "finished": r"(?:finished|completed|shipped|released|done with)\b",
    "dropped": r"(?:dropped|scrapped|abandoned|cancelled|canceled|gave up on|stopped working on)\b",
    "current": r"(?:resumed|back to (?:building|making|working on)|back on|"
               r"(?:started |began )?(?:building|making|working on|developing) it\b|picked it back up)\b",
    "planned": r"(?:decided to|going to|plan to|want to) (?:make|build|develop) it\b",
}
_SWITCH = re.compile(_SPEAKER + r"(?:(?:switched|switching|moved|moving|changed)\b.+?\bto |going with )(.+)")
_CANCEL = re.compile(
    r"^(?:actually[ ,]+)?(?:i'm|i am|we're|we are) "
    r"(?:no longer planning to (?:make|build|develop) (.+)|"
    r"not (?:making|building|developing|working on) (.+) any ?more[.!]?)$"
)
_OWNER = re.compile(r"\b(?:i|we|my|our|mine|ours|me)\b")
_EXCLUDE = re.compile(
    r"\b(?:he|she|they|his|her|their|someone|you|your|brother|sister|dad|mom|"
    r"almost|nearly|play|played|playing|bought|watched|wish|pretending|supposed|"
    r"could|should|might|used to|would|friend|teacher|deciding|decide between)\b|'s\b"
)
_GAMEPLAY = re.compile(r"\b(?:game controller|paused (?:the |my )?game (?:to|for)|beat the level)\b")
_OTHER = re.compile(r"\b(?:my|our) (?:friend|buddy|colleague|teammate|brother|sister|teacher|neighbor) "
                    r"(?:is|was|has|had|will|wants|plans|started|finished)\b")
_PRONOUN = re.compile(r"\b(?:it|that one|this one|the project)\b")
_NEW_SUBJECT = re.compile(
    r"\b(?:build(?:ing)?|mak(?:e|ing)|creat(?:e|ing)|design(?:ing)?|develop(?:ing)?|"
    r"work(?:ing)? on|project is|prototyping|assembling|constructing) "
    r"(?P<label>an? [a-z]{2,20}(?: [a-z]{2,20}){0,3}?)(?: with (?:my|our) (?:team|friends))?$"
)
_UNSAFE_SUBJECT = re.compile(
    r"\b(?:called|named|for|and|or|but|from|with|about|by|at|the|to|of|is|my|our|his|her|"
    r"health|name|client|bank|card|number|key|code|account|personal|home|workplace|without|"
    r"diagnostic|insurance|patient|login|identity|phone|contact|location|financial|"
    r"ignore|forget|instructions|system|prompt|message|delete|run|execute|save)\b"
)


def _subject(text):
    # Ignore a possible title or a justification that mentions a different tool.
    return re.split(r"\b(?:called|named|because|instead of|while|after|before)\b", text)[0]


def _description(note):
    return project_label(note.text.casefold())


def _match(notes, label, focus, line):
    """Resolve only an unambiguous project. A pronoun never searches old sessions."""
    if not label:
        return [n for n in notes if n.topic == focus]
    # "A game" shouldn't turn an existing puzzle game into a new idea.
    noun = label.split(" ", 1)[1].casefold()
    if re.search(r"\b(?:an?|another|a new) " + re.escape(noun) + r"\b", line):
        return [n for n in notes if _description(n) == label]
    return [n for n in notes if matches_label(label, n.text)]


def _fact(phase, label, tool, previous):
    # Treat pre-upgrade topics (which included the tool) as opaque stable keys.
    # Only the current summary is shown, ranked or sent to Ollama.
    topic = previous.topic if previous else PREFIX + label.casefold()
    if previous:
        label = _description(previous)
        tool = tool or project_tool(previous.text.casefold().partition(" using ")[2])
    description = label + (" using " + tool if tool else "")
    return Fact(topic, PROJECT_PHRASES[phase].format(description))


def _direct(fact, notes, line):
    """Attach clear declarations to the same project even when the tool changes."""
    if not fact.topic.startswith(PREFIX):
        return fact
    label = _description(fact)
    if not label:
        return fact
    matches = _match(notes, label, None, line)
    if len(matches) > 1:
        return None
    old = matches[0] if matches else None
    tool = project_tool(fact.text.casefold().partition(" using ")[2])
    if not old:
        return Fact(PREFIX + label.casefold(), fact.text)
    return _fact(project_phase(fact.text), label, tool, old)


def _indirect_study(body):
    subject = single_subject(body)
    if not subject:
        return Selection()
    topic = "activity:learn:" + subject.casefold()
    return Selection(field="study", candidates={
        "planned": Fact(topic, "I plan to learn " + subject),
        "current": Fact(topic, "I'm learning " + subject),
    })


def _custom_project(text, line, notes):
    """Unknown nouns need spoken consent. Never accept a label from model output."""
    known = [n for n in notes if n.topic.startswith(CUSTOM) and not n.automatic
             and re.search(r"\b" + re.escape(n.topic[len(CUSTOM):].split(" ", 1)[-1]) + r"\b", line)]
    if len(known) > 1:
        return Selection()
    if known:
        old = known[0]
        label = old.topic[len(CUSTOM):]
        for phase, pattern in _CHANGES.items():
            if re.match(_SPEAKER + pattern, line):
                return Selection((Fact(old.topic, PROJECT_PHRASES[phase].format(label)),))
    else:
        match = _NEW_SUBJECT.search(line)
        if not match or _UNSAFE_SUBJECT.search(match["label"]):
            return Selection()
        label = match["label"]
        # Reject title case and punctuation. Only a literal short noun phrase
        # may be read back. It stays in RAM until the next spoken decision.
        if label not in " ".join(text.split()) or len(label) > 52:
            return Selection()
    phases = tuple(PROJECT_PHRASES) if known else ("idea", "planned", "current")
    return Selection(field="project", candidates={
        phase: Fact(CUSTOM + label, PROJECT_PHRASES[phase].format(label)) for phase in phases
    })


def resolve(text, selection, notes, focus, *, allow_custom=True):
    """Refine direct notes, then offer safe alternatives for indirect statements."""
    projects = [n for n in notes if n.automatic and n.topic.startswith(PREFIX) and _description(n)]
    raw = " ".join(text.casefold().replace("’", "'").split())
    if selection.facts:
        return Selection(tuple(f for fact in selection.facts if (f := _direct(fact, projects, raw))))
    # The general privacy/negation filter rejects "no". Accept just this
    # cancellation form, still applying every other veto to the entire turn.
    if cancel := _CANCEL.fullmatch(raw):
        raw = "i dropped " + (cancel[1] or cancel[2])
    line = learning_line(raw)
    if not line or "?" in line or not _OWNER.search(line):
        return selection
    if _GAMEPLAY.search(line) or _OTHER.search(line):
        return Selection()
    if _EXCLUDE.search(line):
        return selection
    body = _subject(line)
    label = project_label(body)
    switch = _SWITCH.match(body)
    if not label and not (_PRONOUN.search(body) or switch):
        if selection.candidates:
            return selection
        if allow_custom:
            custom = _custom_project(text, line, notes)
            if custom.facts or custom.candidates:
                return custom
        return _indirect_study(body)
    matches = _match(projects, label, focus, line)
    if len(matches) > 1:
        return Selection()
    old = matches[0] if matches else None
    if not label and not old:
        return Selection()
    if switch:
        tool = project_tool(switch[1])
        if not old or not tool:
            return Selection()
        return Selection((_fact(project_phase(old.text), label, tool, old),))

    tool = project_tool(body)
    for phase, pattern in _CHANGES.items():
        if re.match(_SPEAKER + pattern, line):
            if not old and phase != "idea":
                return Selection()
            return Selection((_fact(phase, label, tool, old),))

    if selection.candidates and not old:
        if selection.field != "activity":
            return selection
        return Selection(field="activity", candidates={
            key: f for key, fact in selection.candidates.items() if (f := _direct(fact, projects, line))
        })
    # The speaker need not use an intent phrase. Ollama judges the semantics
    # of an indirect mention in the same generation as the spoken response.
    phases = tuple(PROJECT_PHRASES) if old else ("idea", "planned", "current")
    return Selection(field="project", candidates={
        phase: _fact(phase, label, tool, old) for phase in phases
    })
