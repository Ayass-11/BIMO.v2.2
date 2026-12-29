"""Turn English project and goal statements into small, local, typed notes.

Only constants from this module can reach a note. In particular, never copy a
name, project title, date, client, place or other part of the transcript.
"""

import re


# The first match is the object of the action. A later tool can qualify it.
_OBJECTS = {
    "game engine": r"game engine",
    "simulator": r"simulator",
    "game": r"(?:video |computer |indie )?game(?! development)",
    "app": r"app(?:lication)?",
    "website": r"web ?site|web page",
    "voice assistant": r"voice (?:ai |controlled )?assistant|voice bot",
    "AI assistant": r"(?:ai|personal|virtual|digital) assistant",
    "assistant": r"assistant",
    "chatbot": r"chat ?bot",
    "bot": r"bot",
    "robot": r"robot",
    "drone": r"drone",
    "script": r"script",
    "API": r"api",
    "server": r"server",
    "database": r"database",
    "portfolio": r"portfolio",
    "prototype": r"prototype",
    "demo": r"demo",
    "tool": r"tool",
    "short film": r"short (?:film|movie)",
    "short video": r"short(?:-form)? video",
    "channel": r"(?:youtube )?channel",
    "video": r"video",
    "animation": r"animation",
    "book": r"book",
    "story": r"story",
    "song": r"song",
    "podcast": r"podcast",
    "presentation": r"presentation",
    "report": r"report",
    "assignment": r"assignment",
    "research project": r"research project",
    "school project": r"(?:school|college|university|class) project",
    "exam": r"(?:final |midterm )?exam|midterm|finals?",
    "internship": r"internship",
}
_FEATURES = {
    "multiplayer": r"multi[ -]?player|co[ -]?op",
    "voice recognition": r"(?:speaker|voice|speech) recognition",
    "voice control": r"voice (?:controls?|commands?)",
    "memory": r"(?:long[ -]term |persistent )?memory",
    "a user interface": r"(?:user |graphical )?interface|gui|ui",
    "local storage": r"local storage|offline storage",
    "offline support": r"offline support|offline mode",
    "music playback": r"music playback|music controls?",
}
_TOOLS = {
    "Unreal Engine": r"unreal(?: engine)?(?: (?:5|five))?|ue5",
    "Unity": r"unity", "Godot": r"godot", "Blender": r"blender",
    "Raspberry Pi": r"raspberry (?:pi|pie)", "Arduino": r"arduino",
    "Python": r"python", "JavaScript": r"java ?script", "Java": r"java",
    "TypeScript": r"type ?script", "C++": r"c(?:\+\+| plus plus)", "C#": r"c(?:#| sharp)",
    "Rust": r"rust", "Flask": r"flask", "React": r"react", "Linux": r"linux",
}
_SUBJECTS = {
    "game development": r"game (?:design|development|programming)",
    "web development": r"web development", "robotics": r"robotics",
    "machine learning": r"machine learning", "programming": r"programming|coding",
    "3D modeling": r"3d model(?:l)?ing", "English": r"english", "Korean": r"korean",
    "Japanese": r"japanese", "Spanish": r"spanish", "French": r"french", "German": r"german",
    "math": r"math(?:s|ematics)?", "guitar": r"guitar",
    "piano": r"piano", "sailing": r"sailing", "climbing": r"(?:rock )?climbing",
}


def _matcher(labels):
    # Labels are in priority order at the same position, e.g. game engine before game.
    patterns = [f"(?P<k{i}>{p})" for i, p in enumerate(labels.values())]
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(patterns) + r")(?!\w)")
    names = tuple(labels)

    def find(text, *, unique=False):
        match = pattern.search(text)
        if unique and match and pattern.search(text, match.end()):
            return None, -1
        return (names[match.lastindex - 1], match.start()) if match else (None, -1)
    return find


_object = _matcher(_OBJECTS)
_tool = _matcher(_TOOLS)
_subject = _matcher({**_SUBJECTS, **_TOOLS})
_feature = _matcher(_FEATURES)

# Match the speaker's intention, including shared work ("we're building...").
_PERSON = r"(?:i(?: am|'m| have|'ve)?|we(?: are|'re| have|'ve)?)"
_INTENT = re.compile(
    rf"^(?:{_PERSON} (?:currently |actually |really |recently |just |also |still |finally |been )*"
    r"(?:(?P<plan>plans? to|planning (?:to|on)|going to|gonna|want to|wanna|intend to|"
    r"hoping to|aiming to|decided to|will|next want to) |"
    r"(?:started (?:to )?|trying to |began |spend my free time ))?"
    r"|(?P<goal>my (?:next )?(?:goal|plan) is (?:to )?|i'll |we'll )"
    r"|(?P<project>(?:my|our) (?:current |new |side |final |latest )?project is )"
    r"|(?P<next>(?:my|our) next project is ))(?P<body>.+)$"
)
_ACTION = re.compile(
    r"^(?:(?P<learn>learn(?:ing)?|study(?:ing)?|practic(?:e|ing))|"
    r"(?P<improve>improv(?:e|ing)|get(?:ting)? better at)|"
    r"(?P<add>add(?:ing)?|implement(?:ing)?|integrat(?:e|ing))|"
    r"(?P<release>releas(?:e|ing)|publish(?:ing)?|launch(?:ing)?|ship(?:ping)?)|"
    r"(?P<prepare>prepar(?:e|ing) for)|(?P<apply>apply(?:ing)? for)|(?P<finish>finish(?:ing)?)|"
    r"(?P<build>work(?:ing)? on|build(?:ing)?|mak(?:e|ing)|develop(?:ing)?|"
    r"creat(?:e|ing)|design(?:ing)?|writ(?:e|ing)|cod(?:e|ing)|program(?:ming)?|"
    r"start(?:ing)?|do(?:ing)?))\s+(.+)$"
)
_VERBS = {
    "build": ("I'm working on", "I plan to build"),
    "add": ("I'm adding", "I plan to add"),
    "learn": ("I'm learning", "I plan to learn"),
    "improve": ("I'm improving my", "I plan to improve my"),
    "prepare": ("I'm preparing for", "I plan to prepare for"),
    "apply": ("I'm applying for", "I plan to apply for"),
    "release": ("I'm releasing", "I plan to release"),
    "finish": ("I'm finishing", "I plan to finish"),
}
_PREFIX = re.compile(
    r"^(?:(?:and|then|so|well|yeah|honestly|actually|you know|by the way|these days|right now|"
    r"currently|lately|tomorrow|today|this (?:week|month|weekend|summer)|"
    r"next (?:week|month|weekend|summer|year)|next|after (?:my )?(?:finals|exams)|"
    r"in my (?:free|spare) time)[ ,]+)+"
)
_QUESTION = re.compile(r"\bwhat (?:projects? are you (?:working on|building)|are you (?:working on|building|making))\??$")
_PLAN_QUESTION = re.compile(r"\bwhat (?:are you (?:planning|going) to (?:build|make)|is your next project)\??$")


def _article(label):
    return ("an " if label.startswith(("a", "e", "i", "o", "AI", "API")) else "a ") + label


def project_label(body):
    """A grounded subject, separate from the tool used to build it."""
    obj, pos = _object(body)
    if not obj or obj in {"internship", "exam"}:
        return None
    if obj in {"game", "app", "simulator"}:
        modifiers = re.findall(
            r"\b(?:co[ -]?op|multiplayer|online|horror|puzzle|cooking|mobile|web|desktop|"
            r"platformer|climbing|bouldering|racing|survival|strategy|rhythm)\b", body[:pos])
        if modifiers:
            names = dict.fromkeys(re.sub(r"co[ -]?op", "co-op", m) for m in modifiers)
            obj = " ".join([*list(names)[:3], obj])
    return _article(obj)


def project_tool(body):
    return _tool(body)[0]


def single_subject(body):
    """Offer a learning topic only if the speaker named exactly one."""
    return _subject(body, unique=True)[0]


def matches_label(label, description):
    """A reference to 'the game' may resolve to a puzzle game, not a game engine."""
    subject = project_label(description.casefold())
    if not subject:
        return False
    if _object(label.casefold())[0] != _object(subject.casefold())[0]:
        return False
    return set(label.split()[1:]) <= set(subject.split()[1:])


def _describe(body, planned, project=False, *, prior_project=False):
    action = _ACTION.fullmatch(body)
    if action:
        kind = next(k for k, v in action.groupdict().items() if v)
        body = action.groups()[-1]
    elif project:
        kind = "build"
    else:
        return None
    if re.search(r"\b(?:someone|someone else's|his|her|their|your|example|fictional)\b|'s\b", body):
        return None
    # Do not interpret a later explanation as the object of the original verb.
    body = re.split(r"\b(?:because|while|but|after|before|instead of|called|named|that|for my friend)\b", body)[0]
    obj, _ = _object(body)
    tool, _ = _tool(body)
    if obj == "exam" and kind in {"learn", "prepare"}:
        kind, label = "prepare", "an exam"
    elif kind in {"learn", "improve"}:
        label, _ = _subject(body)
    elif kind == "add":
        label, _ = _feature(body)
    elif kind in {"prepare", "apply"}:
        label = _article(obj) if obj in {"exam", "internship", "presentation"} else None
    elif kind == "release" and prior_project and re.match(r"it on steam\b", body):
        label = "a project on Steam"
    elif obj and obj not in {"internship", "exam"}:
        label = project_label(body)
        if tool and not re.search(r"\b(?:from|about|to learn|to study)\b", body):
            label += " using " + tool
        if kind == "release" and re.search(r"\bon steam\b", body):
            label += " on Steam"
    elif kind == "build" and re.search(r"\b(?:project|system)\b", body):
        domain, _ = _subject(body)
        if domain:
            label = _article(domain + " project")
        elif re.search(r"\b(?:class|course|school|college|university)\b", body):
            label = "a school project"
        else:
            label = None
    else:
        label = None
    if not label:
        return None
    verb = _VERBS[kind][int(planned)]
    if planned and kind == "build" and action and action["build"].startswith(("work", "do")):
        verb = "I plan to work on"
    return f"activity:{kind}:{label.casefold()}", f"{verb} {label}"


def extract(line: str, previous_reply: str = "") -> list[tuple[str, str]]:
    """At most two independent statements. Questions supply context, never data."""
    notes = {}
    previous = previous_reply.strip().casefold()
    line = re.sub(r"\b(?:my (?:friends?|team) and i|me and my friends?)\b", "we", line)
    parts = re.split(r"[.!;]+|,\s+|\s+(?:and|but)\s+(?=i\b|we\b|my\b|plan\b|want\b|going to\b)", line)
    for index, part in enumerate(parts):
        part = _PREFIX.sub("", part.strip())
        if not part or "?" in part:
            continue
        if notes and part.startswith(("plan to ", "want to ", "going to ")):
            part = "i " + part
        match = _INTENT.fullmatch(part)
        if match:
            pair = _describe(match["body"], bool(match["plan"] or match["goal"] or match["next"]),
                             bool(match["project"] or match["next"]),
                             prior_project=any(k.startswith("activity:build:") for k in notes))
        elif index == 0 and re.match(r"^(?:a|an|my|our) ", part) and (
                _QUESTION.search(previous) or _PLAN_QUESTION.search(previous)):
            pair = _describe(part, bool(_PLAN_QUESTION.search(previous)), project=True)
        else:
            continue
        if pair:
            notes[pair[0]] = pair[1]
            if len(notes) == 2:
                break
    return list(notes.items())


def options(line: str) -> dict[str, tuple[str, str]]:
    """Offer grounded labels to the local model for indirect descriptions."""
    if ("?" in line or re.search(r"\b(?:he|she|they|his|her|their|you|your|played|playing|"
                                 r"friend|mom|dad|sister|brother|finished|abandoned|was|were)\b|'s\b", line)
            or not re.search(r"\b(?:i|we|my|our|me)\b", line)
            or not re.search(r"\b(?:project|progress|goal|plan|next|building|making|developing|"
                             r"working|coding|creating|designing|putting together|"
                             r"spending|spent|weekends|evenings|develop|build|create)\b", line)):
        return {}
    # Both choices use the same user-mentioned object. No free-form model text.
    current = _describe(line, False, project=True)
    planned = _describe(line, True, project=True)
    if not current or not planned:
        return {}
    return {"current": current, "planned": planned}
