import io
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from app.controller import Controller
from app.llm import LLM
from app.main import main
from app.memory import MemoryStore, Style, relevant
from app.turn import Recording


class MemoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "data" / "memory.sqlite3"
        self.store = MemoryStore(self.path)
        self.client = Mock()
        self.client.chat.return_value.message.content = "An ordinary reply."
        # The original opt-in flow remains available through --confirm-memory.
        self.llm = LLM(client=self.client, store=self.store, confirm_memory=True)

    def speak(self, text):
        reply = self.llm.respond(text)
        self.llm.remember_turn(text, reply)
        return reply

    def messages(self):
        return self.client.chat.call_args.kwargs["messages"]

    def test_only_a_confirmed_note_survives_restart(self):
        self.assertIn("save it", self.speak("My favorite color is blue."))
        self.assertFalse(self.path.exists())
        self.speak("Yes, save it!")
        self.assertEqual(self.llm.history, [])
        self.client.chat.assert_not_called()
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.llm = LLM(client=self.client, store=MemoryStore(self.path))
        self.speak("What is my favorite color?")
        self.assertIn("blue", self.messages()[-1]["content"])
        self.assertNotIn("blue", self.messages()[0]["content"])
        self.speak("Explain recursion.")
        self.assertNotIn("blue", str(self.messages()))

    def test_rejection_cancellation_and_expiry_never_save_a_note(self):
        for answer in ["Cancel.", "No, don't save it.", "Yes", "I said save it yesterday."]:
            self.speak("Remember that my bicycle is green.")
            self.speak(answer)
            self.assertNotIn("bicycle", str(self.messages()) if self.client.chat.called else "")
            self.speak("Save it.")
            self.assertFalse(self.store.read()[1])
        with patch("app.recall.monotonic", return_value=10):
            self.speak("Call me River.")
        with patch("app.recall.monotonic", return_value=71):
            self.assertIn("Nothing was saved", self.speak("Save it."))
        self.speak("Call me River.")
        self.llm.reset_history()
        self.speak("Save it.")
        self.assertFalse(self.store.read()[1])

    def test_recall_matches_topics_and_limits_private_context(self):
        for phrase in ("I enjoy climbing", "I like sailing", "I love reading", "I love painting",
                       "My favorite movie is Arrival", "My favorite colour is teal"):
            self.speak("Remember that " + phrase)
            self.speak("Save it.")
        notes = self.store.read()[1]
        self.assertEqual(len(relevant(notes, "What are my hobbies?")), 3)
        self.assertEqual(relevant(notes, "What is my favorite film?"), ["My favorite movie is Arrival"])
        self.assertEqual(relevant(notes, "Do you remember my favorite color?"),
                         ["My favorite colour is teal"])
        self.assertFalse(relevant(notes, "What should we do today?"))

    def test_approval_is_exact_and_not_a_model_action(self):
        self.client.chat.return_value.message.content = "Save it."
        self.speak("Tell me a story.")
        self.speak("Remember that I like sailing.")
        self.speak("Save it and add a second fact.")
        self.assertFalse(self.store.read()[1])
        self.speak("Remember that my password is example.")
        self.assertIsNone(self.llm.memory.pending)
        self.speak("Save it.")
        self.assertFalse(self.store.read()[1])

    def test_corrections_require_fresh_confirmation(self):
        self.speak("Call me River.")
        self.speak("Save it.")
        self.assertIn("Replace", self.speak("My name is Sky."))
        self.speak("Cancel.")
        old = self.store.read()[1][0]
        self.assertEqual(old.text, "Call me River")
        self.speak("Call me Sky.")
        self.speak("Save it.")
        notes = self.store.read()[1]
        self.assertEqual(len(notes), 1)
        self.assertEqual((notes[0].id, notes[0].text), (old.id, "Call me Sky"))
        self.assertTrue(self.store.forget(old.id))
        self.speak("What is my name?")
        self.assertNotIn("Sky", str(self.messages()))

    def test_memory_is_disabled_for_private_runs_and_remote_hosts(self):
        self.store.save("name", "Call me River")
        private = LLM(client=self.client)
        self.assertIn("Private mode", private.respond("Remember that I like skiing."))
        private.respond("What is my name?")
        self.assertNotIn("River", str(self.messages()))
        for kwargs in ({"host": "https://example.org"}, {"model": "test:cloud"}):
            with self.assertRaises(ValueError):
                LLM(client=self.client, store=self.store, **kwargs)

    def test_private_cli_never_opens_a_database(self):
        with patch.object(sys, "argv", ["BIMO", "--private"]), \
                patch("app.main.MemoryStore") as store, \
                patch.dict(sys.modules, {"app.wake_word": Mock(), "ollama": Mock()}), \
                patch("app.main.session_loop", side_effect=KeyboardInterrupt), \
                redirect_stdout(io.StringIO()):
            main()
            store.assert_not_called()

    def test_failure_during_consent_or_silence_disarms_it(self):
        stt, tts = Mock(), Mock()
        controller = Controller(stt, self.llm, tts)
        sample = Recording(np.zeros(1280, dtype=np.int16), 1.0)
        stt.transcribe.return_value = "My name is River."
        tts.speak.side_effect = RuntimeError("private")
        log = io.StringIO()
        with redirect_stdout(log):
            controller.run_once(sample)
            self.speak("Save it.")
            self.speak("Call me River.")
            stt.transcribe.return_value = ""
            controller.run_once(sample)
            self.speak("Save it.")
        self.assertNotIn("River", log.getvalue())
        self.assertFalse(self.store.read()[1])

    def test_manual_mode_cannot_leak_pending_consent(self):
        reply = self.llm.respond("Remember that I like pizza.", manual=True)
        self.assertIn("Hey Bimo", reply)
        self.llm.remember_turn("Remember that I like pizza.", reply)
        self.assertIsNone(self.llm.memory.pending)
        self.assertFalse(self.path.exists())

    def test_style_is_bounded_and_contains_no_transcript(self):
        for _ in range(12):
            self.speak("Dude, tell me about marigolds.")
        self.speak("That was funny.")
        self.speak("Good one!")
        self.assertEqual(self.store.read(), (Style(8, 8, 4), []))
        data = self.path.read_bytes()
        for private in (b"marigolds", b"ordinary reply", b"That was funny"):
            self.assertNotIn(private, data)
        self.llm = LLM(client=self.client, store=MemoryStore(self.path))
        self.speak("Hello!")
        prompt = self.messages()[0]["content"]
        self.assertIn("short first answer", prompt)
        self.assertIn("friendly banter", prompt)
        self.speak("No jokes.")
        self.speak("Explain it.")
        self.assertNotIn("friendly banter", self.messages()[0]["content"])
        self.speak("More detail please.")
        self.speak("More detail please.")
        self.assertEqual(self.store.read()[0].brevity, 0)

    def test_insecure_or_unreadable_storage_does_not_break_chat(self):
        self.path.parent.mkdir(mode=0o700)
        other = self.path.parent / "other"
        other.write_text("never touch me")
        self.path.symlink_to(other)
        with self.assertRaises(OSError):
            self.store.read()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.speak("Explain how a bicycle works."), "An ordinary reply.")
            self.assertIn("can't access", self.speak("Remember that I like blue."))
        self.assertEqual(other.read_text(), "never touch me")
        self.path.unlink()
        self.path.parent.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.store.save("name", "Call me Sky")

    def test_local_management_runs_without_microphone(self):
        def command(*args, answer=""):
            with patch.object(sys, "argv", ["BIMO", *args]), \
                    patch("app.main.MemoryStore", return_value=self.store), \
                    patch("app.main.LLM") as llm, patch("builtins.input", return_value=answer), \
                    redirect_stdout(io.StringIO()) as out:
                main()
                llm.assert_not_called()
                return out.getvalue()

        self.store.save("name", "Call me River")
        self.store.observe(Style(1, 1, 1))
        self.assertIn("Call me River", command("--memories"))
        command("--reset-style")
        self.assertEqual(self.store.read()[0], Style())
        command("--forget", "1")
        self.assertFalse(self.store.read()[1])
        self.store.save("name", "Call me Sky")
        command("--clear-memory", answer="no")
        self.assertTrue(self.store.read()[1])
        command("--clear-memory", answer="DELETE")
        self.assertEqual(self.store.read(), (Style(), []))

    def test_qwen_is_opt_in_only_and_skips_thinking(self):
        self.llm.respond("hello")
        self.assertEqual(self.client.chat.call_args.kwargs["model"], "llama3.1:8b")
        self.assertNotIn("think", self.client.chat.call_args.kwargs)
        LLM(model="qwen3.5:4b", client=self.client, store=self.store).respond("hello")
        self.assertIs(self.client.chat.call_args.kwargs["think"], False)
