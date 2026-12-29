"""Synthetic conversations. No models, microphone or personal profile required."""

from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from app.llm import LLM
from app.memory import MemoryStore, relevant


IDEA = "I'm thinking of making a cooking game with my friends."


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "memory.sqlite3"
        self.client = Mock()
        self.restart()

    def restart(self):
        self.store = MemoryStore(self.path)
        self.bot = LLM(client=self.client, store=self.store)

    def say(self, text, answer="Sounds good."):
        self.client.chat.return_value.message.content = answer
        reply = self.bot.respond(text)
        self.bot.remember_turn(text, reply)
        return reply

    def notes(self):
        return self.store.read()[1]

    def prompt(self):
        return self.client.chat.call_args.kwargs["messages"][-1]["content"]

    def test_idea_recalled_after_restart_without_pretending_it_is_a_plan(self):
        self.say(IDEA)
        self.assertEqual(len(self.notes()), 1)
        idea = self.notes()[0]
        self.assertEqual(idea.source, "Fikir")
        self.assertIn("cooking game", idea.text)
        self.assertNotIn("friends", idea.text)
        self.restart()
        for q in ("What are my plans?", "What am I working on?", "What's my favorite game?"):
            self.say(q)
            self.assertNotIn(idea.text, self.prompt())
        self.say("What was that game idea I mentioned?")
        self.assertIn(idea.text, self.prompt())
        self.say("We started building it in Godot.")
        self.assertEqual([(n.id, n.source, n.text) for n in self.notes()],
                         [(idea.id, "Çalışma", "I'm working on a cooking game using Godot")])

    def test_plan_work_engine_pause_resume_finish_are_one_project(self):
        self.say("I plan to make a cooking game in Godot.")
        original = self.notes()[0]
        for line, source, tool in (
                ("We've switched from Godot to Unity for the cooking game.", "Plan", "Unity"),
                ("I'm making the cooking game now.", "Çalışma", "Unity"),
                ("We put it on hold.", "Beklemede", "Unity"),
                ("I'm back to working on the cooking game.", "Çalışma", "Unity"),
                ("We finally finished the cooking game!", "Bitti", "Unity")):
            with self.subTest(line=line):
                self.say(line)
                self.assertEqual([(n.id, n.source) for n in self.notes()], [(original.id, source)])
                self.assertIn(tool, self.notes()[0].text)
                self.assertNotIn("Godot", self.notes()[0].text)
        self.restart()
        self.assertFalse(self.store.forget(original.id, expected=original.text))
        self.assertFalse(relevant(self.notes(), "What game am I working on?"))
        self.assertFalse(relevant(self.notes(), "What are my plans?"))
        self.say("Which projects did I finish?")
        self.assertIn(self.notes()[0].text, self.prompt())

    def test_change_of_mind_does_not_overwrite_another_game(self):
        self.say("I'm making a puzzle game in Godot.")
        self.say("I want to build a cooking game in Unity.")
        puzzle, cooking = self.notes()
        self.restart()
        self.say("I put the game on hold.")
        self.assertEqual(self.notes(), [puzzle, cooking])
        self.say("I put the cooking game on hold.")
        self.assertEqual(self.notes()[0], puzzle)
        self.assertEqual(self.notes()[1].source, "Beklemede")
        self.restart()
        self.say("Which project did I put on hold?")
        self.assertIn("cooking game", self.prompt())
        self.assertNotIn("puzzle game", self.prompt())
        self.say("I'm no longer planning to make the cooking game.")
        self.assertEqual(self.notes()[1].source, "Vazgeçildi")
        self.assertEqual(relevant(self.notes(), "What am I working on?"), [puzzle.text])
        self.assertFalse(relevant(self.notes(), "Which games do I plan to make?"))

    def test_pronoun_requires_an_immediately_grounded_turn(self):
        self.say("I'm working on a website.")
        self.say("What time is it?")
        self.say("We've put it on hold.")
        self.assertEqual(self.notes()[0].source, "Çalışma")
        self.restart()
        self.say("I put it on hold.")
        self.assertEqual(self.notes()[0].source, "Çalışma")
        self.say("What am I working on?")
        self.say("I put it on hold.")
        self.assertEqual(self.notes()[0].source, "Beklemede")

    def test_indirect_wording_uses_bounded_choice_no_second_model_call(self):
        line = "That puzzle game of mine has taken over all my evenings."
        self.assertEqual(self.say(line, '{"reply":"How is it going?","project":"current"}'),
                         "How is it going?")
        self.client.chat.assert_called_once()
        choices = self.client.chat.call_args.kwargs["format"]["properties"]["project"]["enum"]
        self.assertIn("none", choices)
        self.assertIn("idea", choices)
        self.assertNotIn("finished", choices)
        self.assertEqual([n.text for n in self.notes()], ["I'm working on a puzzle game"])
        self.restart()
        self.say("My puzzle game has been gathering dust.", '{"reply":"Taking a break?","project":"paused"}')
        self.assertEqual(self.notes()[0].source, "Beklemede")

    def test_untrusted_fields_and_ambiguous_replies_never_change_a_project(self):
        line = "That puzzle game of mine has taken over all my evenings."
        for raw in ('{"reply":"Fine.","project":"none"}', 'Fine.',
                    '{"reply":"Fine.","project":"hacked"}',
                    '{"reply":"Fine.","project":"current","note":"raw"}',
                    '{"reply":"Fine.","project":["current"]}'):
            self.assertEqual(self.say(line, raw), "Fine.")
            self.assertFalse(self.notes())

    def test_explicit_subject_and_independent_feature_goal_survive_progress(self):
        self.say("I plan to build a puzzle game.")
        self.say("I'm making a puzzle game in Godot and I want to add multiplayer.")
        self.assertEqual([n.text for n in self.notes()],
                         ["I'm working on a puzzle game using Godot", "I plan to add multiplayer"])

    def test_pre_upgrade_note_keeps_id_and_never_overwrites_approved_memory(self):
        self.store.save("activity:build:a game using unity", "I'm working on a game using Unity", learned_at=0)
        legacy = self.notes()[0]
        self.say("We switched from Unity to Godot for the game.")
        self.assertEqual([(n.id, n.text) for n in self.notes()],
                         [(legacy.id, "I'm working on a game using Godot")])
        self.store.save(self.notes()[0].topic, self.notes()[0].text)
        self.say("I put the game on hold.")
        self.assertEqual(self.notes()[0].source, "Onaylı")
        self.assertEqual(len(self.notes()), 1)

    def test_never_learn_private_or_third_party_changes(self):
        self.say("I'm building a cooking game.")
        before = self.notes()
        for line in ("My brother put his cooking game on hold.", "Have we finished the cooking game?",
                     "I almost finished the cooking game.", "If I dropped my cooking game, I'd miss it.",
                     "I finished the cooking game, but keep that between us.", "We haven't finished the cooking game.",
                     "I'm thinking of making a private app.", "I'm thinking of making a bot. Off the record.",
                     "I'm considering making an app with my password.", "My friend is thinking of making a game.",
                     "I dropped the cooking game. Just kidding.", "We plan to finish the cooking game."):
            with self.subTest(line=line):
                self.say(line)
                if "plan to finish" not in line:
                    self.assertEqual(self.notes(), before)
                else:
                    self.assertEqual(self.notes()[0], before[0])

    def test_pending_updates_die_on_failed_playback_and_external_deletion(self):
        self.say("I'm making a game in Godot.")
        project = self.notes()[0]
        self.bot.respond("I paused the game.")
        self.bot.cancel_proposal()
        self.assertEqual(self.notes(), [project])
        line = "I'm making a game in Unity."
        answer = self.bot.respond(line)
        MemoryStore(self.path).forget(project.id)
        self.bot.remember_turn(line, answer)
        self.say("We put it on hold.")
        self.assertFalse(self.notes())
        self.assertNotIn("Godot", str(self.client.chat.call_args))

    def test_debug_and_database_do_not_leak_names_or_chat(self):
        log = io.StringIO()
        self.bot = LLM(client=self.client, store=self.store, memory_debug=True)
        with redirect_stdout(log):
            self.say("I'm thinking of making a cooking game called Pinecone with River.", "Hilarious!")
        self.assertEqual(len(self.notes()), 1)
        for word in ("Pinecone", "River", "Hilarious", "thinking of making"):
            self.assertNotIn(word, log.getvalue())
            self.assertNotIn(word.encode(), self.path.read_bytes())
        self.assertNotIn("cooking", log.getvalue())

    def test_declining_a_plan_with_an_explicit_target_and_privacy_veto(self):
        self.say("I plan to build a game in Godot.")
        self.say("Actually, we're going with Unity.")
        self.assertIn("Unity", self.notes()[0].text)
        self.say("I'm not making the game anymore, but don't save this.")
        self.assertEqual(self.notes()[0].source, "Plan")
        self.say("Actually, I'm not making the game anymore.")
        self.assertEqual(self.notes()[0].source, "Vazgeçildi")
        self.assertFalse(relevant(self.notes(), "What am I going to build?"))

    def test_do_not_feed_incompatible_work_or_interests_into_a_question(self):
        self.say("I'm making a game in Godot.")
        self.say("I like chess.")
        for question in ("How does a computer work?", "Which website am I working on?",
                         "Which games do I like?", "Which app am I going to build?"):
            with self.subTest(question=question):
                self.say(question)
                self.assertNotIn("Godot", self.prompt())
        self.say("Which game am I working on?")
        self.assertIn("Godot", self.prompt())
        self.assertNotIn("chess", self.prompt())

    def test_playing_a_game_is_not_editing_a_project(self):
        self.say("I'm making a game in Godot.")
        before = self.notes()
        for line in ("I paused the game to check my messages.", "I play a game every day.",
                     "I finished playing a game.", "I paused the game for a minute.",
                     "I dropped the game controller.", "I almost finished the game."):
            self.say(line)
            self.assertNotIn("format", self.client.chat.call_args.kwargs)
            self.assertEqual(self.notes(), before)

    def test_an_indirect_subject_can_be_a_goal_without_a_fixed_sentence(self):
        self.say("Korean is at the top of my list this year.", '{"reply":"Great.","study":"planned"}')
        self.assertEqual([n.text for n in self.notes()], ["I plan to learn Korean"])
        self.say("Korean has taken over our evenings.", '{"reply":"Wow.","study":"current"}')
        self.assertEqual([n.text for n in self.notes()], ["I'm learning Korean"])
        self.say("What language am I learning?")
        self.assertIn("I'm learning Korean", self.prompt())
        self.assertEqual(self.client.chat.call_count, 3)

    def test_no_indirect_selection_from_a_doubt_a_quote_or_someone_else(self):
        for line in ("My friend usually studies Korean.", "I might learn Python.",
                     "What if I study Korean?", "My teacher said I should learn Korean.",
                     "I study Korean. Keep it private.", "I don't like Python.",
                     "I'm trying to decide between learning Korean and Japanese."):
            self.say(line, '{"reply":"Okay.","study":"current"}')
            self.assertNotIn("format", self.client.chat.call_args.kwargs)
            self.assertFalse(self.notes())

    def test_generic_new_idea_does_not_demote_an_active_specific_project(self):
        self.say("I'm making a cooking game.")
        old = self.notes()[0]
        self.say("I'm thinking of making another game.")
        self.assertEqual(self.notes()[0], old)
        self.say("I'm thinking about building a game.")
        self.assertEqual(self.notes()[0], old)
        self.assertEqual([n.source for n in self.notes()], ["Çalışma", "Fikir"])
        self.say("I finished the game.")
        self.assertEqual(self.notes()[0], old)

    def test_explicit_preference_and_technical_topic_have_separate_recall(self):
        self.say("I plan to learn Korean.")
        self.say("I'm learning Python.")
        self.assertEqual(relevant(self.notes(), "What language am I learning?"), ["I'm learning Python"])
        self.assertEqual(relevant(self.notes(), "Which language do I plan to learn?"), ["I plan to learn Korean"])

    def test_a_read_only_topic_does_not_participate_in_pronoun_guessing(self):
        self.say("I'm making a game.")
        self.say("I'm building a weather station.", '{"reply":"Cool.","project":"current"}')
        self.say("Yes.")
        before = self.notes()
        self.restart()
        self.say("What am I working on?")
        self.say("I put it on hold.")
        self.assertEqual(self.notes(), before)

    def test_stale_project_snapshot_cannot_replace_a_newer_status(self):
        self.say("I'm making an app.")
        other = LLM(client=self.client, store=MemoryStore(self.path))
        stale = "I'm making an app in React."
        reply = other.respond(stale)
        self.say("I dropped the app.")
        newer = self.notes()[0]
        other.remember_turn(stale, reply)
        self.assertEqual(self.notes(), [newer])
