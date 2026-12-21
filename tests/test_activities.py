"""Automatic project memory. All transcripts here are synthetic."""

from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from app.learning import select
from app.llm import LLM
from app.memory import MemoryStore, relevant


class ActivityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "memory.sqlite3"
        self.store = MemoryStore(self.path)
        self.client = Mock()
        self.client.chat.return_value.message.content = "How's it going?"
        self.llm = LLM(client=self.client, store=self.store)

    def say(self, line, **kwargs):
        reply = self.llm.respond(line, **kwargs)
        self.llm.remember_turn(line, reply)
        return reply

    def notes(self):
        return self.store.read()[1]

    def test_project_and_plan_from_one_turn_without_a_save_prompt(self):
        line = "My friends and I are making a co-op cooking game in Unreal Engine. I want to add multiplayer."
        reply = self.llm.respond(line)
        self.assertEqual(reply, "How's it going?")
        self.client.chat.assert_called_once()
        self.assertNotIn("format", self.client.chat.call_args.kwargs)
        self.assertFalse(self.notes())
        self.llm.remember_turn(line, reply)
        work = "I'm working on a co-op cooking game using Unreal Engine"
        plan = "I plan to add multiplayer"
        self.assertEqual([(n.source, n.text) for n in self.notes()], [("Çalışma", work), ("Plan", plan)])
        self.llm = LLM(client=self.client, store=MemoryStore(self.path))
        for question, expected, other in [
                ("What am I working on?", work, plan), ("What are my plans?", plan, work),
                ("What do I want to do next?", plan, work)]:
            self.llm.reset_history()
            self.say(question)
            messages = self.client.chat.call_args.kwargs["messages"]
            self.assertIn(expected, messages[-1]["content"])
            self.assertNotIn(other, str(messages))
            self.assertNotIn(expected, messages[0]["content"])
        self.assertFalse(relevant(self.notes(), "What is the capital of France?"))

    def test_recognize_natural_descriptions_without_extra_inference(self):
        examples = [
            ("I've been building a game in my free time.", "I'm working on a game"),
            ("So, we're developing a horror game with Unity.", "I'm working on a horror game using Unity"),
            ("I'm working on a voice assistant with a Raspberry Pie. Any advice?",
             "I'm working on a voice assistant using Raspberry Pi"),
            ("My current project is a mobile app.", "I'm working on a mobile app"),
            ("My next project is a website.", "I plan to build a website"),
            ("I'm gonna make a game in Godot after my exams.", "I plan to build a game using Godot"),
            ("I've been building a robot with my team.", "I'm working on a robot"),
            ("I'm writing a Python script.", "I'm working on a script using Python"),
            ("I'm learning java script.", "I'm learning JavaScript"),
            ("My plan is to learn C plus plus after finals.", "I plan to learn C++"),
            ("Next year I plan to apply for an internship.", "I plan to apply for an internship"),
            ("I've been trying to improve my English.", "I'm improving my English"),
            ("I plan to finish my report tomorrow.", "I plan to finish a report"),
            ("I have plans to release a demo on Steam.", "I plan to release a demo on Steam"),
            ("I just started studying for my final exam.", "I'm preparing for an exam"),
        ]
        for line, expected in examples:
            with self.subTest(line=line):
                self.assertEqual([f.text for f in select(line).facts], [expected])
        for line in ("I'm building an app and plan to add voice control.",
                     "We're making an app, and then I want to add voice commands."):
            self.assertEqual([f.text for f in select(line).facts],
                             ["I'm working on an app", "I plan to add voice control"])

    def test_short_answer_uses_only_an_immediate_project_question(self):
        self.client.chat.return_value.message.content = "Sounds good. What are you working on?"
        self.say("Hey there.")
        self.say("A puzzle game in Godot.")
        self.assertEqual([n.text for n in self.notes()], ["I'm working on a puzzle game using Godot"])
        self.llm.reset_history()
        self.say("A website.")
        self.assertEqual(len(self.notes()), 1)
        self.store.clear()
        self.say("A robot.")
        self.assertFalse(self.notes())

    def test_indirect_project_decision_is_bounded_in_the_same_chat_request(self):
        line = "The game I'm putting together is finally taking shape."
        self.client.chat.return_value.message.content = '{"reply":"Nice!","activity":"current"}'
        self.assertEqual(self.say(line), "Nice!")
        self.client.chat.assert_called_once()
        props = self.client.chat.call_args.kwargs["format"]["properties"]
        self.assertEqual(props["activity"]["enum"], ["none", "current", "planned"])
        self.assertEqual([n.text for n in self.notes()], ["I'm working on a game"])
        self.store.clear()
        for answer in ('{"reply":"Fine.","activity":"none"}', '{"reply":"Fine.","activity":"hacked"}',
                       '{"reply":"Fine.","activity":"current","note":"store this"}',
                       '{"reply":"Fine.","activity":["current"]}', 'Fine.'):
            self.client.chat.return_value.message.content = answer
            self.assertEqual(self.say(line), "Fine.")
            self.assertFalse(self.notes())

    def test_avoid_sensitive_inferred_or_third_party_projects(self):
        for line in (
            "My friend is making a game.", "They are building a website.",
            "I might create a game.", "We used to work on a drone.",
            "I was working on a game.", "I'm not making a game.",
            "He said I'm working on a website.", "What if I plan to build a bot?",
            "I'm developing an app, keep this between us.", "I play a game every day.",
            "I'm planning to make a game but don't save this.", "I'm working on a private app.",
            "I'm writing a script with my API key.", "I am working on a medical app.",
            "I'm working on an app?", "I love this idea. Can you make a game?",
            "I want to play a game.", "I'm working on a project called Example.",
        ):
            with self.subTest(line=line):
                selection = select(line)
                self.assertFalse(selection.facts)
                self.assertFalse(selection.candidates)

    def test_no_names_or_transcripts_in_notes_or_diagnostics(self):
        log = io.StringIO()
        self.llm = LLM(client=self.client, store=self.store, memory_debug=True)
        with redirect_stdout(log):
            self.say("I'm developing a game called Moonbeam with Alex.", manual=True)
            self.say("I am developing a game with Alex.")
            self.say("Hi there.")
        self.assertEqual([n.text for n in self.notes()], ["I'm working on a game"])
        self.assertIn("selected=1 saved=1", log.getvalue())
        self.assertIn("selected=1 saved=0", log.getvalue())
        self.assertIn("selected=0 saved=0", log.getvalue())
        for word in ("moonbeam", "alex", "developing", "how's it going"):
            self.assertNotIn(word, log.getvalue().casefold())
            self.assertNotIn(word.encode(), self.path.read_bytes().lower())
        self.assertNotIn("game", log.getvalue())

    def test_progress_replaces_matching_plan_and_stale_delete_cannot_remove_it(self):
        self.say("I'll learn Python.")
        plan = self.notes()[0]
        self.say("I'm learning Python.")
        self.assertEqual([(n.id, n.text) for n in self.notes()], [(plan.id, "I'm learning Python")])
        self.assertFalse(self.store.forget(plan.id, expected=plan.text))
        self.assertFalse(relevant(self.notes(), "What are my plans?"))

    def test_no_writes_on_canceled_turn_external_clear_private_or_confirm_mode(self):
        line = "I'm building a game and plan to add multiplayer."
        self.llm.respond(line)
        self.llm.cancel_proposal()
        self.say("Hello.")
        self.assertFalse(self.notes())
        answer = self.llm.respond(line)
        self.store.clear()
        self.llm.remember_turn(line, answer)
        self.assertFalse(self.notes())
        for store in (None, self.store):
            self.llm = LLM(client=self.client, store=store, confirm_memory=bool(store))
            self.say(line)
            self.assertFalse(self.notes())
