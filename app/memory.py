"""Local profile for one Linux account. Never store recordings or chat history."""

import os
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import stat

from app.activities import matches_label, project_label
from app.learning import categories, project_phase
from app.projects import CUSTOM


MAX_NOTES = 80
MAX_CHARS = 160
STORE_ERRORS = (OSError, sqlite3.Error)


@dataclass(frozen=True)
class Style:
    brevity: int = 0
    casual: int = 0
    humor: int = 0

    def hints(self, humor_enabled: bool) -> str:
        # Only constant strings can enter the system instructions.
        hints = []
        if self.brevity >= 4:
            hints.append("Favor a short first answer. Give more detail on request.")
        elif self.brevity <= -4:
            hints.append("They appreciate explanations. Add a concrete example when useful.")
        if self.casual >= 4:
            hints.append("They sound informal. Relax your phrasing without copying every expression.")
        if humor_enabled:
            if self.humor >= 4:
                hints.append("They tend to enjoy friendly banter when the moment is light.")
            elif self.humor <= -4:
                hints.append("Keep teasing rare. Let them initiate jokes.")
        if not hints:
            return ""
        return "\nPast style preferences, subordinate to the current request:\n" + "\n".join(hints)


@dataclass(frozen=True)
class Note:
    id: int
    topic: str
    text: str
    automatic: bool = False

    @property
    def source(self) -> str:
        if not self.automatic:
            return "Onaylı"
        if self.topic.startswith("activity:"):
            return {
                "current": "Çalışma", "planned": "Plan", "idea": "Fikir",
                "paused": "Beklemede", "finished": "Bitti", "dropped": "Vazgeçildi",
            }[project_phase(self.text)]
        return "Otomatik"


_ALIASES = {
    "colour": "color", "movies": "movie", "films": "movie", "film": "movie",
    "games": "game", "sports": "sport", "hobbies": "hobby", "interests": "hobby", "studying": "study",
    "studies": "study", "projects": "project", "working": "work", "building": "work",
    "plans": "plan", "planning": "plan", "goals": "goal", "learning": "learn",
    "making": "work", "developing": "work",
    "ideas": "idea", "considering": "idea", "brainstorming": "idea",
    "shelved": "paused", "pause": "paused", "hold": "paused",
    "finish": "finished", "completed": "finished", "complete": "finished",
    "abandoned": "dropped", "drop": "dropped", "canceled": "dropped", "cancelled": "dropped",
}


def _terms(text: str) -> set[str]:
    # Ignore common words so a generic question doesn't retrieve someone's profile.
    skip = {"the", "and", "you", "with", "my", "your", "should", "what", "which", "that",
            "are", "was", "for", "how", "can", "have", "about", "would", "could", "this",
            "again", "remind", "remember", "tell", "want", "some", "like", "love", "really",
            "why", "just", "did", "favorite", "favourite", "know", "please"}
    return {_ALIASES.get(w, w) for w in re.findall(r"\w+", text.casefold())
            if len(w) > 2 and w not in skip}


def relevant_notes(notes: list[Note], question: str) -> list[Note]:
    terms = _terms(question)
    personal = re.search(r"\b(?:i|me|my|mine|we|our|ours|us|remember|mentioned)\b", question, re.I)
    if re.search(r"\b(?:what (?:am i|are we) going to|what do (?:i|we) want to|next (?:project|step))\b",
                 question, re.I):
        terms.add("plan")
    preferences = re.search(r"\bwhat (?:do i (?:like|love|enjoy)|are my favorites)\b", question, re.I)
    # A status query must not recall an incompatible project just because it
    # shares the same noun ("Which game am I working on?" vs a shelved game).
    status = terms & {"idea", "paused", "finished", "dropped"}
    if not status:
        if terms & {"plan", "goal"}:
            status = {"plan"}
        elif "work" in terms:
            status = {"work"}
    likes = re.search(r"\b(?:favou?rites?|do i (?:like|love|enjoy))\b", question, re.I)
    studying = re.search(r"\b(?:am i|are we) (?:currently )?(?:studying|learning)\b", question, re.I)
    label = project_label(re.sub(r"\b(games|apps|websites|videos)\b", lambda m: m[0][:-1], question.casefold()))
    ranked = []
    for note in notes:
        score = len(terms & _terms(note.text))
        if note.topic == "name":
            # A confirmed form of address is useful in casual conversation too.
            score = 2 if terms & {"name", "call", "nickname"} else 0.5
        if note.topic == "project" and terms & {"work", "project"}:
            score += 1
        custom = note.topic.startswith(CUSTOM)
        if note.automatic or custom:
            tags = categories(note.topic, note.text)
            if note.topic.startswith("activity:"):
                if likes or (status and not status & tags):
                    continue
                if studying and ("study" not in tags or "work" not in tags):
                    continue
                if label and not matches_label(label, note.text):
                    continue
                if not personal and not label and not (custom and score):
                    continue
                words = terms - {"plan", "work", "project", "goal", "using", "building",
                                 "put", "stopped", "pursuing", "idea", "paused", "finished", "dropped"}
                score = len(words & _terms(note.text))
                if status:
                    score += 2
            elif status and not likes:
                continue
            score += len(terms & tags)
        if (preferences or ("hobby" in terms and not note.automatic)) and re.match(
                r"i (like|love|enjoy)\b|my hobbies|my hobby", note.text, re.I):
            score += 1
        if score:
            ranked.append((score, note.id, note))
    return [note for _, _, note in sorted(ranked, reverse=True)[:3]]


def relevant(notes: list[Note], question: str) -> list[str]:
    return [note.text for note in relevant_notes(notes, question)]


class MemoryStore:
    def __init__(self, path: Path | None = None):
        self.path = path or Path.home() / ".local" / "share" / "bimo" / "memory.sqlite3"

    @contextmanager
    def _db(self):
        directory = self.path.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise PermissionError("BIMO needs a private data directory")
        # Do not follow links or change an unrelated file's permissions.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_nlink != 1 or info.st_mode & 0o077):
                raise PermissionError("BIMO needs a private data file")
        finally:
            os.close(fd)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS style (
                id INTEGER PRIMARY KEY CHECK (id=1), brevity INTEGER, casual INTEGER, humor INTEGER)""")
            db.execute("""CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT UNIQUE, body TEXT NOT NULL,
                automatic INTEGER NOT NULL DEFAULT 0)""")
            if "automatic" not in {r[1] for r in db.execute("PRAGMA table_info(notes)")}:
                # Existing notes were explicitly approved. Preserve them and their IDs.
                db.execute("ALTER TABLE notes ADD COLUMN automatic INTEGER NOT NULL DEFAULT 0")
            db.execute("CREATE TABLE IF NOT EXISTS resets (id INTEGER PRIMARY KEY, generation INTEGER)")
            yield db

    @staticmethod
    def _generation(db) -> int:
        row = db.execute("SELECT generation FROM resets WHERE id=1").fetchone()
        return row[0] if row else 0

    def snapshot(self) -> tuple[Style, list[Note], int]:
        if not self.path.exists() and not self.path.is_symlink():
            return Style(), [], 0
        with self._db() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT brevity, casual, humor FROM style WHERE id=1").fetchone()
            notes = [Note(i, topic, body, bool(auto)) for i, topic, body, auto in
                     db.execute("SELECT id, topic, body, automatic FROM notes ORDER BY id")]
            return Style(*row) if row else Style(), notes, self._generation(db)

    def read(self) -> tuple[Style, list[Note]]:
        style, notes, _ = self.snapshot()
        return style, notes

    def observe(self, signal: Style):
        if signal == Style():
            return
        with self._db() as db:
            db.execute("""INSERT INTO style VALUES (1, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    brevity=max(-8,min(8,brevity+excluded.brevity)),
                    casual=max(-8,min(8,casual+excluded.casual)),
                    humor=max(-8,min(8,humor+excluded.humor))""",
                       (signal.brevity, signal.casual, signal.humor))

    def save(self, topic: str, text: str, *, learned_at: int | None = None,
             expected: tuple[int, str | None] | None = None) -> bool:
        """Check the snapshot again under the write lock after speech or consent."""
        if not 0 < len(text) <= MAX_CHARS or not text.isprintable():
            raise ValueError("Invalid note")
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            automatic = learned_at is not None
            old = db.execute("SELECT body, automatic FROM notes WHERE topic=?", (topic,)).fetchone()
            generation = self._generation(db)
            if topic.startswith(CUSTOM) and (automatic or expected is None):
                return False
            if expected is not None and expected != (generation, old[0] if old else None):
                return False
            if automatic:
                if generation != learned_at or (old and not old[1]):
                    return False
                if (old and old[0] == text) or db.execute(
                        "SELECT 1 FROM notes WHERE body=? COLLATE NOCASE", (text,)).fetchone():
                    return False
            if not old and db.execute("SELECT count(*) FROM notes").fetchone()[0] >= MAX_NOTES:
                return False
            db.execute("""INSERT INTO notes(topic, body, automatic) VALUES (?, ?, ?)
                ON CONFLICT(topic) DO UPDATE SET body=excluded.body, automatic=excluded.automatic""",
                       (topic, text, int(automatic)))
        return True

    @staticmethod
    def _invalidate(db):
        db.execute("""INSERT INTO resets VALUES (1,1)
            ON CONFLICT(id) DO UPDATE SET generation=generation+1""")

    def forget(self, note_id: int, *, expected: str | None = None) -> bool:
        with self._db() as db:
            deleted = db.execute("DELETE FROM notes WHERE id=? AND (? IS NULL OR body=?)",
                                 (note_id, expected, expected)).rowcount
            if deleted:
                self._invalidate(db)
            return bool(deleted)

    def reset_style(self):
        with self._db() as db:
            db.execute("DELETE FROM style")

    def clear(self):
        with self._db() as db:
            db.execute("DELETE FROM notes")
            db.execute("DELETE FROM style")
            self._invalidate(db)
