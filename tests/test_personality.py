import unittest
from unittest.mock import Mock

from app.llm import LLM
from app.personality import humor_request


class PersonalityTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.chat.return_value.message.content = "A reply."
        self.llm = LLM(client=self.client)

    def prompt(self, text="How was that?"):
        self.llm.respond(text)
        messages = self.client.chat.call_args.kwargs["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[-1], {"role": "user", "content": text})
        return messages[0]["content"]

    def complete(self, text):
        self.llm.remember_turn(text, self.llm.respond(text))

    def test_only_explicit_standalone_switches_are_local(self):
        for phrase in ("No jokes.", "BIMO, stop joking, please!", "Please stop teasing me"):
            self.assertIs(humor_request(phrase), False)
        for phrase in ("Jokes are fine!", "Hey Bimo, you can joke again."):
            self.assertIs(humor_request(phrase), True)
        for phrase in ("He said no jokes.", "I never said jokes are fine.",
                       "No jokes about this one, please.", "What does stop joking mean?"):
            self.assertIsNone(humor_request(phrase))

    def test_switch_applies_after_playback_and_outlasts_the_history_window(self):
        acknowledgment = self.llm.respond("No jokes.")
        self.client.chat.assert_not_called()
        self.assertTrue(self.llm.humor)
        self.llm.remember_turn("No jokes.", acknowledgment)
        for _ in range(12):
            self.llm.remember_turn("Good one!", "Thanks.")
        self.assertNotIn("No jokes.", [m["content"] for m in self.llm.history])
        self.assertIn("turned off jokes", self.prompt())
        self.complete("Jokes are fine.")
        self.assertEqual(self.client.chat.call_count, 1)
        self.assertTrue(self.llm.humor)
        self.assertNotIn("turned off jokes", self.prompt())

    def test_feedback_fades_and_assistant_cannot_reinforce_itself(self):
        normal = self.prompt()
        self.llm.remember_turn("Tell me more.", "Nice one!")
        self.assertEqual(self.prompt(), normal)
        self.complete("That was funny!")
        familiar = self.prompt()
        self.assertNotEqual(familiar, normal)
        for _ in range(3):
            self.llm.remember_turn("Go on.", "Good one.")
        self.assertEqual(self.prompt(), familiar)
        self.llm.remember_turn("Thanks.", "Okay.")
        self.assertEqual(self.prompt(), normal)

    def test_session_reset_and_no_personal_text_in_instructions(self):
        original = self.prompt()
        self.llm.remember_turn("private example", "private reply")
        self.assertEqual(self.prompt("private request"), original)
        self.complete("No jokes")
        self.llm.reset_history()
        self.assertEqual(self.prompt(), original)
        self.assertEqual(len(self.client.chat.call_args.kwargs["messages"]), 2)


class ConversationToneTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.chat.return_value.message.content = "Okay."
        self.bot = LLM(client=self.client)

    def turn(self, text):
        self.bot.remember_turn(text, self.bot.respond(text))
        return self.client.chat.call_args.kwargs["messages"][0]["content"]

    def test_venting_overrides_banter_and_keeps_private_words_out_of_system(self):
        self.turn("That was funny!")
        self.assertIn("banter", self.turn("Go on."))
        prompt = self.turn("I had a rough day with Marigold. I just need you to listen.")
        self.assertIn("No advice", prompt)
        self.assertNotIn("banter", prompt)
        self.assertNotIn("Marigold", prompt)
        self.assertNotIn("banter", self.turn("And it kept getting worse."))
        self.assertNotIn("No advice", self.turn("What should I do next?"))
        self.assertTrue(self.bot.humor)

    def test_a_missed_joke_does_not_reinforce_a_previous_laugh(self):
        self.turn("Good one!")
        prompt = self.turn("That wasn't funny.")
        self.assertIn("apologize", prompt)
        self.assertNotIn("banter", prompt)
        self.assertNotIn("banter", self.turn("Let's talk about the game."))
        self.turn("Well played!")
        self.assertIn("banter", self.turn("What's next?"))

    def test_direct_requests_and_support_do_not_change_the_session_switch(self):
        self.assertIn("trade-off", self.turn("Be honest, is this worth building?"))
        self.assertIn("brief acknowledgment", self.turn("I just need a quiet minute."))
        self.assertIn("Skip jokes", self.turn("I'm really overwhelmed."))
        self.assertIn("answer first", self.turn("Just give me the answer please."))
        self.assertTrue(self.bot.humor)
        self.turn("No jokes.")
        self.assertIn("turned off jokes", self.turn("Be honest with me."))
        self.assertFalse(self.bot.humor)
        self.bot.reset_history()
        self.assertIn("friendly tone", self.turn("Hey!"))
