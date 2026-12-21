import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from app.controller import Controller
from app.learning import select
from app.llm import LLM
from app.memory import MemoryStore
from app.review import _panel
from app.turn import Recording


class AutomaticTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "memory.sqlite3"
        self.store = MemoryStore(self.path)
        self.client = Mock()
        self.client.chat.return_value.message.content = "Which route do you want to try?"
        self.llm = LLM(client=self.client, store=self.store)

    def say(self, message, **kwargs):
        answer = self.llm.respond(message, **kwargs)
        self.llm.remember_turn(message, answer)
        return answer

    def notes(self):
        return self.store.read()[1]

    def test_natural_interests_keep_the_live_conversation_and_one_short_fact(self):
        line = "I love climbing, but I'm terrible at it."
        reply = self.llm.respond(line)
        self.assertEqual(reply, "Which route do you want to try?")
        self.assertIsNone(self.llm.memory.pending)
        self.assertEqual(self.notes(), [])
        self.llm.remember_turn(line, reply)
        self.client.chat.assert_called_once()
        self.assertEqual(self.notes()[0].text, "I enjoy climbing")
        self.assertTrue(self.notes()[0].automatic)
        self.assertNotIn(b"terrible", self.path.read_bytes())
        self.assertNotIn(b"route", self.path.read_bytes())
        self.assertEqual(self.llm.history[-2]["content"], line)
        self.say("I'm really into climbing.")
        self.assertEqual(len(self.notes()), 1)
        self.llm = LLM(client=self.client, store=MemoryStore(self.path))
        self.say("What are my hobbies?")
        messages = self.client.chat.call_args.kwargs["messages"]
        self.assertIn("I enjoy climbing", messages[-1]["content"])
        self.assertNotIn("climbing", messages[0]["content"])

    def test_favorites_can_be_corrected_without_replaying_old_value(self):
        self.say("My favorite color is green!", manual=True)
        note = self.notes()[0]
        self.say("Actually, my favourite colour is blue.")
        self.assertNotIn("Local notes", self.client.chat.call_args.kwargs["messages"][-1]["content"])
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.notes()[0].text, "My favorite color is blue")
        self.assertEqual(note.id, self.notes()[0].id)
        self.assertFalse(self.store.forget(note.id, expected=note.text))

    def test_conversation_can_recall_an_interest_by_category(self):
        self.say("Dude, I'm a huge fan of bouldering.")
        self.say("I like to play chess.")
        self.say("Teal is my favorite color.")
        self.say("I enjoy pizza.")
        for question, expected in (
            ("Which sports am I into?", ["I enjoy bouldering"]),
            ("Which games do I like?", ["I enjoy chess"]),
            ("What are my hobbies?", ["I enjoy chess", "I enjoy bouldering"]),
            ("What's my favourite colour?", ["My favorite color is teal"]),
        ):
            with self.subTest(question=question):
                self.llm.reset_history()
                self.say(question)
                prompt = self.client.chat.call_args.kwargs["messages"][-1]["content"]
                self.assertCountEqual([n.text for n in self.notes() if n.text in prompt], expected)

    def test_implicit_habit_uses_one_call_and_speaks_only_the_reply(self):
        sentence = "After class I usually go sailing."
        self.client.chat.return_value.message.content = '{"reply":"What kind of boat?", "interest":"sailing"}'
        self.assertEqual(self.say(sentence), "What kind of boat?")
        self.client.chat.assert_called_once()
        form = self.client.chat.call_args.kwargs["format"]
        self.assertEqual(form["properties"]["interest"]["enum"], ["none", "sailing"])
        self.assertEqual(self.notes()[0].text, "I enjoy sailing")
        self.assertNotIn("interest", self.llm.history[-1]["content"])

    def test_model_cannot_add_arbitrary_notes_or_topics(self):
        sentence = "I usually go sailing with the club."
        for raw in ('{"reply":"Okay","interest":"none"}',
                    '{"reply":"Okay","interest":"hiking"}',
                    '{"reply":"Okay","interest":"sailing","fact":"invented"}',
                    '{"reply":"Okay","interest":"private information"}',
                    'Sounds good.'):
            self.client.chat.return_value.message.content = raw
            self.say(sentence)
            self.assertFalse(self.notes())
        self.client.chat.return_value.message.content = '{"reply":"broken'
        self.assertFalse(self.llm.respond(sentence))
        self.assertFalse(self.notes())

    def test_only_clear_first_person_facts_are_automatic(self):
        for sentence in (
            "I used to love climbing.", "Do I like chess?", "I don't like chess.",
            "I like chess today.", "My friend loves chess.", 'She said "I love chess."',
            "My friend thinks I usually go climbing.", "My name is River.",
            "Call me River.", "I'm working on my private project.",
            "My favorite game is my secret.", "I love chess, but don't remember that.",
            "I like chess if I have to.", "I might like sailing.",
            "My address is Example Street.", "I like my doctor.", "My password is chess.",
            "I love playing pretend.", "Remember that my phone number is 123456.",
            "What is my favorite color?", "My favorite color is a private sentence.",
            "I love climbing. Just kidding.", "I enjoy climbing, not really.",
            "I love climbing, keep that between us.", "I like chess. Off the record.",
            "I like sailing, please keep this to yourself.", "I love gaming. Stop saving notes.",
            "I usually go sailing, but this is confidential.", "I like jazz, dont save this."
        ):
            with self.subTest(sentence=sentence):
                self.assertIsNone(select(sentence).fact)
                self.assertFalse(select(sentence).candidates)
        self.client.chat.return_value.message.content = "I love chess."
        self.say("Tell me about your interests.")
        self.assertFalse(self.notes())

    def test_no_learning_on_failed_audio_or_in_private_mode(self):
        stt, tts = Mock(), Mock()
        stt.transcribe.return_value = "I really enjoy music."
        tts.speak.side_effect = RuntimeError("no speaker")
        with redirect_stdout(io.StringIO()):
            Controller(stt, self.llm, tts).run_once(Recording(np.zeros(8000, np.int16), 0))
        self.say("Thanks.")
        self.assertFalse(self.notes())
        self.llm = LLM(client=self.client)
        self.say("I love climbing.")
        self.say("Every weekend I go sailing.")
        self.assertNotIn("format", self.client.chat.call_args.kwargs)
        self.assertFalse(self.notes())

    def test_external_deletion_resets_stale_context_during_live_voice_session(self):
        self.say("I love climbing.")
        note = self.notes()[0]
        other = MemoryStore(self.path)
        self.llm.respond("I like climbing.")
        self.assertTrue(other.forget(note.id, expected=note.text))
        self.llm.remember_turn("I like climbing.", "Really?")
        self.assertFalse(self.notes())  # no late write after deletion
        self.say("What do you know about my hobbies?")
        messages = self.client.chat.call_args.kwargs["messages"]
        self.assertEqual(len(messages), 2)
        self.assertNotIn("climbing", str(messages))
        self.say("I love sailing.")
        other.clear()
        self.say("What are my hobbies?")
        self.assertNotIn("sailing", str(self.client.chat.call_args.kwargs["messages"]))

    def test_temporary_read_failure_after_deletion_does_not_replay_history(self):
        self.say("I love climbing.")
        self.store.clear()
        with patch.object(self.store, "snapshot", side_effect=OSError), redirect_stdout(io.StringIO()):
            self.say("What are my hobbies?")
        self.assertNotIn("climbing", str(self.client.chat.call_args.kwargs["messages"]))

    def test_review_tracks_selected_note_and_cancels_if_it_changes(self):
        self.say("My favorite color is green.")
        screen = Mock()
        screen.getmaxyx.return_value = (24, 90)

        def keys():
            yield ord("d")
            self.say("My favorite color is blue.")
            yield 13  # Changed while confirmation was open. Keep the new value.
            self.assertEqual(self.notes()[0].text, "My favorite color is blue")
            yield ord("D")
            self.say("I like sailing.")
            yield 10  # New row at the top. Delete only the previously selected color.
            yield ord("q")

        screen.getch.side_effect = keys()
        with patch("app.review.curses.curs_set"), patch("app.review.curses.has_colors", return_value=False):
            _panel(screen, self.store)
        self.assertEqual([note.text for note in self.notes()], ["I enjoy sailing"])

    def test_old_schema_is_migrated_and_approved_preference_is_preserved(self):
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT UNIQUE, body TEXT NOT NULL)")
            db.execute("INSERT INTO notes VALUES (7, 'favorite:color', 'My favorite color is green')")
        db.close()
        self.path.chmod(0o600)
        self.say("My favorite color is blue.")
        old = self.notes()[0]
        self.assertEqual((old.id, old.text, old.automatic), (7, "My favorite color is green", False))
        self.say("I enjoy sailing.")
        self.assertEqual(len(self.notes()), 2)
        self.assertTrue(self.notes()[-1].automatic)

    def test_no_eviction_or_unapproved_overwrite_when_full(self):
        with patch("app.memory.MAX_NOTES", 1):
            self.say("I like chess.")
            self.say("I like sailing.")
        self.assertEqual([note.text for note in self.notes()], ["I enjoy chess"])
