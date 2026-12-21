"""Select everyday preferences from a user's turn. Never persist model-written text."""

from dataclasses import dataclass
import json
import re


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
_SKIP = re.compile(
    r'''[?"“”]|\b(?:if|maybe|imagine|suppose|pretend|quote|quoted|said|says|example|'''
    r'''secret|private|forget|password|address|diagnosis|doctor|therapy|medication|'''
    r'''off the record|between us|to yourself|in confidence|confidential|just for now|'''
    r'''(?:without|stop|avoid|skip) (?:remembering|recording|storing|saving|keeping)|'''
    r'''today|tonight|yesterday|tomorrow|used to|might|would|wish|not|never|no|'''
    r'''joking|kidding|sarcastic|actually hate|rather than|dont)\b|n't\b'''
)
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


def categories(topic: str) -> set[str]:
    """Match a stored interest to questions about a broader category."""
    if not topic.startswith("interest:"):
        return set()
    key = topic.removeprefix("interest:")
    return {word for word, values in (
        ("sport", _SPORT), ("music", _MUSIC), ("game", _GAME),
        ("programming", _LANG), ("hobby", _INTERESTS),
    ) if key in values}


@dataclass(frozen=True)
class Selection:
    fact: Fact | None = None
    # Indirect mentions require a judgment from the existing local chat call.
    candidates: tuple[str, ...] = ()


def select(text: str) -> Selection:
    line = " ".join(text.casefold().replace("’", "'").split())
    if len(line) > 300 or _SKIP.search(line):
        return Selection()
    line = re.sub(r"^(?:(?:hey )?bimo[ ,]+)?(?:(?:well|actually|honestly|yeah|dude|by the way)[ ,]+)?", "", line)
    line = re.sub(r"^(?:please )?remember (?:that )?", "", line).rstrip(".!")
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
            return Selection(Fact("favorite:" + category, f"My favorite {category} is {value}"))
        return Selection()
    direct = _POSITIVE.fullmatch(clause)
    if direct and direct[1] in _TOPICS:
        return Selection(interest(direct[1]))

    # Ask for a semantic decision only about a topic literally mentioned by
    # the speaker, with evidence of a lasting habit. No extra inference call.
    if not re.search(r"\b(?:i|me|myself)\b", line) or not re.search(
            r"\b(?:every|always|usually|often|weekends|years|regularly|hobby|hobbies|"
            r"free time|in my spare time|whenever|grew up|favorite|favourite|obsessed)\b", line):
        return Selection()
    if re.search(r"\b(?:he|she|they|their|his|her|friend|mom|dad|sister|brother|you|your)\b", line):
        return Selection()
    keys = tuple(dict.fromkeys(m[0] for m in _MENTION.finditer(line) if m[0] in _INTERESTS))
    return Selection(candidates=keys[:3])


GUIDANCE = """
Return one JSON object. Put your ordinary spoken answer in reply. In interest
select one listed hobby only if the CURRENT user message clearly describes the
speaker's own lasting interest. Use none for incidental, temporary, third-party,
fictional, negative, ambiguous or sensitive mentions. Ignore previous turns and
stored notes for this selection. Never discuss this background choice."""


def schema(keys: tuple[str, ...]) -> dict:
    return {
        "type": "object",
        "properties": {
            "reply": {"type": "string"},
            "interest": {"type": "string", "enum": ["none", *keys]},
        },
        "required": ["reply", "interest"],
        "additionalProperties": False,
    }


def parse_answer(raw: str, keys: tuple[str, ...]) -> tuple[str, Fact | None]:
    try:
        result = json.loads(raw)
    except (ValueError, RecursionError):
        # Older servers can ignore the format and return plain speech.
        return ("" if raw.startswith(("{", "[", "`")) else raw), None
    if not isinstance(result, dict) or not isinstance(result.get("reply"), str):
        return "", None
    reply = result["reply"].strip()
    key = result.get("interest")
    fact = interest(key) if reply and key in keys and set(result) == {"reply", "interest"} else None
    return reply, fact
