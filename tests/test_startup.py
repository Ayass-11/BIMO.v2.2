import io
import sys
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from unittest.mock import Mock, patch

from app.main import main


class SpeechDependencyTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("kokoro"), "Install requirements.txt for the spaCy test")
    def test_kokoro_spacy_plugin_imports_offline(self):
        # Loading this plugin failed during English voice setup on PyTorch 2.16.
        from spacy_curated_transformers.pipeline import CuratedTransformer

        self.assertTrue(callable(CuratedTransformer))


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.modules = {name: Mock() for name in (
            "app.wake_word", "kokoro", "sounddevice", "ollama", "faster_whisper"
        )}
        self.speaker = self.modules["sounddevice"]
        self.whisper = self.modules["faster_whisper"].WhisperModel
        self.kokoro = self.modules["kokoro"].KPipeline
        self.kokoro.return_value.return_value = [(None, None, [0.1, 0.2])]
        self.session = Mock(side_effect=KeyboardInterrupt)

    def start(self, *args):
        with patch.dict(sys.modules, self.modules), patch.object(sys, "argv", ["BIMO", *args]), \
                patch("app.main.session_loop", self.session), redirect_stdout(self.output):
            main()

    def test_warmup_reuses_speech_models_before_listening(self):
        def listen(wake, controller):
            self.speaker.wait.assert_called_once()
            self.assertIs(controller.stt.model, self.whisper.return_value)
            self.assertIs(controller.tts.pipeline, self.kokoro.return_value)
            raise KeyboardInterrupt

        self.session.side_effect = listen
        self.start("--warmup", "--show-text")
        self.session.assert_called_once()
        self.whisper.assert_called_once()
        self.kokoro.assert_called_once()
        self.modules["ollama"].Client.return_value.chat.assert_not_called()

    def test_normal_start_remains_silent_and_lazy(self):
        self.start()
        self.session.assert_called_once()
        self.whisper.assert_not_called()
        self.kokoro.assert_not_called()
        self.speaker.play.assert_not_called()

    def test_sound_check_failure_precedes_ready_and_microphone(self):
        self.kokoro.side_effect = AttributeError("missing dependency API")
        with self.assertRaisesRegex(AttributeError, "missing dependency API"):
            self.start("--warmup")
        self.assertNotIn("[BIMO] Ready.", self.output.getvalue())
        self.session.assert_not_called()
