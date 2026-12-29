"""Consent for previously unknown subjects, using only synthetic utterances."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app.llm import LLM
from app.memory import MemoryStore, relevant


LINE = "I'm building a weather station."
ANSWER = '{"reply":"Will it measure wind?","project":"current"}'


class NewTopicTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = MemoryStore(Path(temp.name) / "memory.sqlite3")
        self.client = Mock()
        self.llm = LLM(client=self.client, store=self.store)

    def say(self, text, answer="Okay.", **kwargs):
        self.client.chat.return_value.message.content = answer
        reply = self.llm.respond(text, **kwargs)
        self.llm.remember_turn(text, reply)
        return reply

    def notes(self):
        return self.store.read()[1]

    def test_unfamiliar_topic_is_spoken_first_and_needs_an_explicit_yes(self):
        offer = self.say(LINE, ANSWER)
        self.assertIn("weather station", offer)
        self.assertIn("remember", offer)
        self.assertEqual(offer.count("?"), 1)
        self.client.chat.assert_called_once()
        self.assertFalse(self.store.path.exists())
        self.say("Yes, please.")
        self.assertEqual(self.client.chat.call_count, 1)
        self.assertEqual([(n.source, n.text) for n in self.notes()],
                         [("Onaylı", "I'm working on a weather station")])
        self.llm = LLM(client=self.client, store=self.store)
        self.say("What am I working on?")
        request = self.client.chat.call_args.kwargs["messages"]
        self.assertIn("weather station", request[-1]["content"])
        self.assertNotIn("weather station", request[0]["content"])
        self.assertFalse(relevant(self.notes(), "What are my plans?"))
        self.say(LINE, ANSWER)
        self.assertIsNone(self.llm.memory.pending)
        self.assertEqual(len(self.notes()), 1)

    def test_rejection_wrong_approval_reset_timeout_deletion_and_audio_failure(self):
        for event in ("No.", "Yes?", "interrupt", "silence", "timeout", "clear", "manual"):
            with self.subTest(event=event):
                self.say(LINE, ANSWER)
                self.assertIsNotNone(self.llm.memory.pending)
                if event == "interrupt":
                    self.llm.reset_history()
                elif event == "silence":
                    self.llm.cancel_proposal()
                elif event == "clear":
                    self.store.clear()
                elif event == "timeout":
                    with patch("app.recall.monotonic", return_value=1e15):
                        self.say("Yes.")
                elif event == "manual":
                    self.say("Yes.", manual=True)
                else:
                    self.say(event)
                self.say("Yes.")
                self.assertFalse(self.notes())
        self.client.chat.return_value.message.content = ANSWER
        self.llm.respond(LINE)
        self.assertIsNone(self.llm.memory.pending)
        self.llm.cancel_proposal()
        self.say("Yes.")
        self.assertFalse(self.notes())

    def test_speaker_approval_is_not_model_controlled_or_automatic(self):
        for response in ('{"reply":"Yes","project":"none"}',
                         '{"reply":"Okay","project":"current","subject":"a secret"}',
                         '{"reply":"Sure","project":"invented"}', "Yes."):
            self.say(LINE, response)
            self.assertIsNone(self.llm.memory.pending)
            self.assertFalse(self.notes())
        self.say(LINE, ANSWER)
        self.say("What time is it?", "Yes.")
        self.assertFalse(self.notes())
        self.assertIsNone(self.llm.memory.pending)

    def test_no_proposals_for_private_quoted_sensitive_or_manual_requests(self):
        for line in ("I'm building a weather station. Don't remember that.",
                     "I'm building a medical device.", "I'm building a credit card reader.",
                     "I'm building a weather station called River.", "I'm building a private key.",
                     "I'm building a Cedar Tower.", "I'm building a 123456 transmitter.",
                     "She said I'm building a weather station.", "Am I building a weather station?",
                     "My friend is building a weather station."):
            with self.subTest(line=line):
                self.say(line, ANSWER)
                self.assertIsNone(self.llm.memory.pending)
                self.assertFalse(self.notes())
        self.say(LINE, manual=True)
        self.assertIsNone(self.llm.memory.pending)
        # Earlier public turns can update the three numeric style scores.
        before = self.store.path.read_bytes()
        self.llm = LLM(client=self.client, store=None)
        self.say(LINE)
        self.assertIsNone(self.llm.memory.pending)
        self.assertNotIn("format", self.client.chat.call_args.kwargs)
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_explicit_status_update_of_confirmed_project_requires_fresh_consent(self):
        self.say(LINE, ANSWER)
        self.say("Yes.")
        old = self.notes()[0]
        self.say("I finished the weather station.")
        self.say("No.")
        self.assertEqual(self.notes(), [old])
        self.say("I finished the weather station.")
        self.say("Yes.")
        self.assertEqual([(n.id, n.text) for n in self.notes()], [(old.id, "I finished a weather station")])
        self.assertFalse(relevant(self.notes(), "What am I working on?"))
        self.assertTrue(relevant(self.notes(), "Which projects have I finished?"))

    def test_proposal_does_not_write_chat_or_log_text(self):
        self.llm = LLM(client=self.client, store=self.store, memory_debug=True)
        log = io.StringIO()
        with redirect_stdout(log):
            self.say("I'm building a weather station with my friends.", ANSWER)
            self.say("Yes.")
        self.assertTrue(self.notes())
        self.assertNotIn(b"friends", self.store.path.read_bytes())
        self.assertNotIn(b"measure wind", self.store.path.read_bytes())
        self.assertNotIn("weather", log.getvalue())
