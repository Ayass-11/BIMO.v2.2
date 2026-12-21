"""Select work, plans and preferences. Never persist model-written text."""

from dataclasses import dataclass, field
import json
import re

from app import activities


# The vocabulary is also the storage boundary. New entries must be non-sensitive
# public topics. Never use arbitrary transcript spans as a fallback.
def _values(text):
    return {v.casefold(): v for v in text.split("|")}


_SPORT = _values(
    "climbing|rock climbing|bouldering|sailing|hiking|mountaineering|running|cycling|"
    "basketball|football|soccer|tennis|volleyball|swimming|skiing|snowboarding|surfing|"
    "skating|skateboarding|badminton|table tennis|yoga|weightlifting|boxing|archery"
)
_MUSIC = _values("jazz|rock|pop|hip hop|rap|K-pop|classical music|electronic music|metal|indie rock")
_LANG = _values("Python|Java|JavaScript|TypeScript|C++|C#|Rust|Go|Kotlin|Swift|Ruby")
_GAME = _values("Minecraft|chess|League of Legends|FIFA|Roblox|Valorant|Rocket League|Stardew Valley")
_HOBBY = _values(
    "coding|programming|game development|robotics|gaming|video games|board games|reading|"
    "drawing|painting|photography|cooking|baking|camping|traveling|gardening|writing|"
    "guitar|piano|drums|music|movies|anime|Korean dramas|science fiction|3D modeling"
)
_COLORS = _values("red|blue|green|teal|purple|yellow|pink|black|white|orange|gray|grey|navy|turquoise")
_FOOD = _values("pizza|pasta|sushi|burgers|ramen|chocolate|ice cream|coffee|tea|green tea")
_FAVORITES = {
    "color": _COLORS, "sport": _SPORT, "game": _GAME, "music genre": _MUSIC,
    "programming language": _LANG, "food": _FOOD, "drink": _FOOD,
    "hobby": {**_HOBBY, **_SPORT, **_GAME},
}
_INTERESTS = {**_SPORT, **_HOBBY, **_GAME, **_MUSIC}
_TOPICS = {**_INTERESTS, **_LANG, **_FOOD}
_TOPICS.pop("go")  # Too ambiguous outside an explicit programming language choice.
_MENTION = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_TOPICS, key=len, reverse=True))) + r")(?!\w)")
_VETO = re.compile(
    r'''["“”@]|\b(?:if|maybe|imagine|suppose|pretend|quote|quoted|said|says|example|'''
    r'''secret|private|forget|password|address|diagnosis|doctor|therapy|medication|'''
    r'''passcode|phone number|bank account|api key|access token|confidential|medical|'''
    r'''off the record|between us|to yourself|in confidence|just for now|'''
    r'''(?:without|stop|avoid|skip) (?:remembering|recording|storing|saving|keeping)|'''
    r'''used to|might|would|wish|not|never|no|'''
    r'''joking|kidding|sarcastic|actually hate|rather than|dont)\b|n't\b'''
)
_TEMPORARY = re.compile(r"[?]|\b(?:today|tonight|yesterday|tomorrow)\b")
_POSITIVE = re.compile(
    r"(?:i (?:really |absolutely |just )?(?:love|like|enjoy|adore)|"
    r"i(?: am|'m) (?:really )?(?:into|a (?:big |huge )?fan of|passionate about)|"
    r"i(?: have|'ve) always (?:loved|liked|enjoyed)) "
    r"(?:(?:playing|going|doing|to play|to go) )?(.+)"
)


@dataclass(frozen=True)
class Fact:
    topic: str
    text: str


def interest(key: str) -> Fact:
    label = _TOPICS[key]
    return Fact("interest:" + key, "I enjoy " + label)


def categories(topic: str, text: str = "") -> set[str]:
    """Match a stored note to questions about a broader category."""
    if topic.startswith("activity:"):
        tags = {"plan", "goal"} if text.startswith("I plan to ") else {"work", "project"}
        if topic.startswith("activity:learn:"):
            tags |= {"learn", "study"}
        return tags
    if not topic.startswith("interest:"):
        return set()
    key = topic.removeprefix("interest:")
    return {word for word, values in (
        ("sport", _SPORT), ("music", _MUSIC), ("game", _GAME),
        ("programming", _LANG), ("hobby", _INTERESTS),
    ) if key in values}


@dataclass(frozen=True)
class Selection:
    facts: tuple[Fact, ...] = ()
    # Indirect mentions require a judgment from the existing local chat call.
    candidates: dict[str, Fact] = field(default_factory=dict)
    field: str = "interest"

    @property
    def fact(self):
        return self.facts[0] if self.facts else None

    def guidance(self):
        if self.field == "interest":
            return GUIDANCE
        return WORK_GUIDANCE + json.dumps({k: fact.text for k, fact in self.candidates.items()})

    def output_format(self):
        return {
            "type": "object",
            "properties": {
                "reply": {"type": "string"},
                self.field: {"type": "string", "enum": ["none", *self.candidates]},
            },
            "required": ["reply", self.field],
            "additionalProperties": False,
        }


def select(text: str, *, previous_reply: str = "") -> Selection:
    line = " ".join(text.casefold().replace("’", "'").split())
    if len(line) > 500 or _VETO.search(line):
        return Selection()
    line = re.sub(r"^(?:(?:hey )?bimo[ ,]+)?(?:(?:well|actually|honestly|yeah|dude|you know|by the way)[ ,]+)?", "", line)
    line = re.sub(r"^(?:please )?remember (?:that )?", "", line).rstrip(".!")
    work = activities.extract(line, previous_reply)
    if work:
        return Selection(tuple(Fact(*pair) for pair in work))
    line = re.sub(r"[.! ,]+(?:what about you|how about you|you know)\?$", "", line)
    if _TEMPORARY.search(line):
        return Selection()
    # Only the preference can become a fact, never an explanation after it.
    clause = re.split(r"[,.;!]|\s+(?:but|because|although|even though)\s+", line, maxsplit=1)[0].strip()
    if fav := re.fullmatch(r"my favou?rite ([a-z ]+) is (.+)", clause):
        category, choice = fav.groups()
    elif fav := re.fullmatch(r"(.+) is my favou?rite ([a-z ]+)", clause):
        choice, category = fav.groups()
    else:
        category = choice = None
    if category:
        category = category.replace("colour", "color")
        value = _FAVORITES.get(category, {}).get(choice)
        if value:
            return Selection((Fact("favorite:" + category, f"My favorite {category} is {value}"),))
        return Selection()
    direct = _POSITIVE.fullmatch(clause)
    if direct and direct[1] in _TOPICS:
        return Selection((interest(direct[1]),))

    choices = activities.options(line)
    if choices:
        return Selection(field="activity", candidates={k: Fact(*v) for k, v in choices.items()})

    # Ask for a semantic decision only about a topic literally mentioned by
    # the speaker, with evidence of a lasting habit. No extra inference call.
    if not re.search(r"\b(?:i|me|myself)\b", line) or not re.search(
            r"\b(?:every|always|usually|often|weekends|years|regularly|hobby|hobbies|"
            r"free time|in my spare time|whenever|grew up|favorite|favourite|obsessed)\b", line):
        return Selection()
    if re.search(r"\b(?:he|she|they|their|his|her|friend|mom|dad|sister|brother|you|your)\b", line):
        return Selection()
    keys = tuple(dict.fromkeys(m[0] for m in _MENTION.finditer(line) if m[0] in _INTERESTS))
    return Selection(candidates={key: interest(key) for key in keys[:3]})


GUIDANCE = """
Return one JSON object. Put your ordinary spoken answer in reply. In interest
select one listed hobby only if the CURRENT user message clearly describes the
speaker's own lasting interest. Use none for incidental, temporary, third-party,
fictional, negative, ambiguous or sensitive mentions. Ignore previous turns and
stored notes for this selection. Never discuss this background choice."""


WORK_GUIDANCE = """
Return one JSON object. In reply, answer normally. For activity choose a key ONLY
if its full description follows from the CURRENT user's own words. Use none for
casual mentions, third parties, completed work, hypotheticals, sensitive details,
playing a game, or uncertainty. Do not rely on saved notes, previous turns or
your own response for this decision. Never discuss the choice. Options: """


def parse_answer(raw: str, selection: Selection) -> tuple[str, Fact | None]:
    try:
        result = json.loads(raw)
    except (ValueError, RecursionError):
        # Older servers can ignore the format and return plain speech.
        return ("" if raw.startswith(("{", "[", "`")) else raw), None
    if not isinstance(result, dict) or not isinstance(result.get("reply"), str):
        return "", None
    reply = result["reply"].strip()
    key = result.get(selection.field)
    if not reply or not isinstance(key, str) or set(result) != {"reply", selection.field}:
        return reply, None
    return reply, selection.candidates.get(key)
