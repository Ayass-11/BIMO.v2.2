"""Test the local diagnostic without a live model or a real profile."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from config.settings import LLM_MODEL
from tools.check_memory import exercise


class ScriptedClient:
    def chat(self, *, model, messages, **options):
        current = messages[-1]["content"]
        if "format" in options:
            fields = options["format"]["properties"]
            field, = set(fields) - {"reply"}
            reply = json.dumps({"reply": "Sounds good.", field: "current"})
        else:
            reply = "The cooking game." if "cooking game" in current else "Okay."
        return SimpleNamespace(message=SimpleNamespace(content=reply))


class DiagnosticTests(unittest.TestCase):
    def test_demo_exercises_the_whole_script_in_an_isolated_profile(self):
        with patch.object(Path, "home", side_effect=AssertionError("real profile")), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(exercise(LLM_MODEL, client=ScriptedClient()), [])

    def test_demo_reports_missed_memories(self):
        client = ScriptedClient()
        client.chat = lambda **kw: SimpleNamespace(message=SimpleNamespace(content="I don't know."))
        with redirect_stdout(io.StringIO()):
            failures = exercise(LLM_MODEL, client=client)
        self.assertIn("New session mentions cooking", failures)
        self.assertIn("Indirect description recognized", failures)
        self.assertIn("New wording needs consent", failures)
