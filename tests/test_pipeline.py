import io
import math
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from app.controller import Controller
from app.llm import LLM
from app.session import session_loop
from app.state import BIMOState
from app.stt import STT
from app.tts import TTS
from app.turn import CaptureError, Recording
from config.settings import SPEECH_END_SILENCE_MS


def recording(manual=False):
    return Recording(np.zeros(16000, dtype=np.int16), 1.0, manual=manual)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        stream = redirect_stdout(self.output)
        stream.__enter__()
        self.addCleanup(stream.__exit__, None, None, None)
        self.client = Mock()
        self.client.chat.return_value.message.content = "private answer"
        self.llm = LLM(client=self.client)
        self.stt, self.tts = Mock(), Mock()
        self.stt.transcribe.return_value = "private question"
        self.tts.speak.return_value = 3.0
        self.controller = Controller(self.stt, self.llm, self.tts)

    def test_first_play_and_finish_are_separate_and_include_capture_tail(self):
        with patch("app.controller.perf_counter", side_effect=[1.75, 2, 2, 2.5, 2.5, 9.0]):
            timing = self.controller.run_once(recording())
        self.assertEqual(timing.capture_tail, 0.75)
        self.assertEqual(timing.stt, 0.25)
        self.assertEqual(timing.llm, 0.5)
        self.assertEqual(timing.tts_to_first_play, 0.5)
        self.assertEqual(timing.end_to_first_play, 2.0)
        self.assertEqual(timing.end_to_finish, 8.0)
        self.assertIn("end_to_first_play=2000ms", self.output.getvalue())
        self.assertNotIn("private", self.output.getvalue())
        self.assertEqual(self.controller.state, BIMOState.IDLE)

    def test_latency_summary_separates_first_turn_and_ignores_failures(self):
        self.tts.speak.side_effect = [6.0, 1.5, OSError("failed"), 2.5]
        for _ in range(4):
            self.controller.run_once(recording())
        self.controller.report_latency()
        self.assertIn("First successful turn: 5000ms", self.output.getvalue())
        self.assertIn("Next turns (n=2): median=1000ms", self.output.getvalue())

    def test_blank_transcript_or_reply_never_enters_history(self):
        self.stt.transcribe.return_value = " "
        self.assertIsNone(self.controller.run_once(recording()))
        self.client.chat.assert_not_called()
        self.stt.transcribe.return_value = "test"
        self.client.chat.return_value.message.content = None
        self.assertIsNone(self.controller.run_once(recording()))
        self.tts.speak.assert_not_called()
        self.assertFalse(self.llm.history)

    def test_failures_preserve_prior_turns_and_never_log_provider_text(self):
        self.llm.remember_turn("a", "b")
        for stage, method in (("STT", self.stt.transcribe),
                              ("LLM", self.client.chat), ("TTS", self.tts.speak)):
            with self.subTest(stage=stage):
                method.side_effect = RuntimeError("private diagnostic")
                self.assertIsNone(self.controller.run_once(recording()))
                method.side_effect = None
                self.assertIn(f"[ERROR][{stage}]", self.output.getvalue())
                self.assertNotIn("private", self.output.getvalue())
                self.assertEqual([m["content"] for m in self.llm.history], ["a", "b"])
                self.assertEqual(self.controller.state, BIMOState.IDLE)

    def test_displaying_text_requires_explicit_opt_in(self):
        self.controller.show_text = True
        self.controller.run_once(recording())
        self.assertIn("private question", self.output.getvalue())
        self.assertIn("private answer", self.output.getvalue())

    def test_context_is_bounded_in_pairs(self):
        with patch("app.llm.LLM_MAX_HISTORY", 5):
            for i in range(5):
                self.llm.remember_turn(f"q{i}", f"a{i}")
        self.assertEqual([m["content"] for m in self.llm.history], ["q3", "a3", "q4", "a4"])
        with patch("app.llm.LLM_MAX_HISTORY", 0):
            self.llm.remember_turn("x", "y")
        self.assertFalse(self.llm.history)

    def test_bye_and_manual_requests_isolate_sessions(self):
        wake = Mock()
        capture = Mock(side_effect=[recording(), recording(), None, recording(True)])
        session_loop(wake, self.controller, capture=capture)
        self.assertFalse(self.llm.history)
        self.tts.speak.assert_called_with("See you later!")
        session_loop(wake, self.controller, capture=capture)
        self.assertFalse(self.llm.history)
        requests = [call.kwargs["messages"] for call in self.client.chat.call_args_list]
        self.assertEqual([len(messages) for messages in requests], [2, 4, 2])
        self.assertEqual([call.kwargs["in_session"] for call in capture.call_args_list],
                         [False, True, True, False])

    def test_dropped_capture_and_keyboard_interrupt_clear_context(self):
        for failure in (CaptureError("overflow"), KeyboardInterrupt()):
            self.llm.remember_turn("x", "y")
            wake = Mock()
            try:
                session_loop(wake, self.controller, capture=Mock(side_effect=failure))
            except KeyboardInterrupt:
                self.assertIsInstance(failure, KeyboardInterrupt)
            self.assertEqual(self.controller.state, BIMOState.IDLE)
            self.assertFalse(self.llm.history)
            wake.reset.assert_called_once()
        self.client.chat.assert_not_called()

    def test_models_load_once_and_first_play_precedes_the_first_wait(self):
        modules = {name: Mock() for name in ("sounddevice", "kokoro", "faster_whisper")}
        sd = modules["sounddevice"]
        whisper = modules["faster_whisper"].WhisperModel
        kokoro = modules["kokoro"].KPipeline
        whisper.return_value.transcribe.return_value = ([SimpleNamespace(text=" hello")], None)
        chunk = np.ones(300, np.float32)
        kokoro.return_value.return_value = [(None, None, a) for a in (None, [], chunk, chunk)]
        now = [2.0]

        def wait():
            now[0] += 5

        sd.wait.side_effect = wait
        stt, tts = STT(), TTS()
        self.assertFalse(whisper.called or kokoro.called)
        with patch.dict(sys.modules, modules), patch("app.tts.perf_counter", side_effect=lambda: now[0]):
            for i in range(2):
                self.assertEqual(stt.transcribe(recording().audio), "hello")
                self.assertEqual(tts.speak("answer"), 2 + i * 10)
                self.assertFalse(tts.is_speaking)
        self.assertEqual(sd.play.call_count, 4)
        self.assertEqual(sd.wait.call_count, 4)
        whisper.assert_called_once()
        kokoro.assert_called_once()

    def test_no_audio_and_playback_errors_reach_controller(self):
        tts = TTS()
        sd = Mock()
        with patch.dict(sys.modules, sounddevice=sd):
            tts.pipeline = Mock(return_value=[])
            with self.assertRaisesRegex(RuntimeError, "no audio"):
                tts.speak("test")
            tts.pipeline.return_value = [(None, None, np.ones(2))]
            sd.play.side_effect = OSError("unavailable")
            with self.assertRaises(OSError):
                tts.speak("test")
        self.assertFalse(tts.is_speaking)

    def test_wake_request_follow_up_and_bye_use_one_stream_per_capture(self):
        sd, keyboard, webrtcvad = MagicMock(), MagicMock(), Mock()
        opened = []
        silent = np.zeros((1280, 1), np.int16)
        signal = np.ones_like(silent)
        # Wake with no gap, first sentence, next sentence, then Bye.
        sentence = [signal] * 3 + [silent] * math.ceil(SPEECH_END_SILENCE_MS / 80)
        inputs = iter([[silent] + sentence, sentence, [silent]])

        def input_stream(**kwargs):
            chunks = next(inputs)
            stream = MagicMock()
            stream.__enter__.return_value.read.side_effect = [(b, False) for b in chunks]
            opened.append(stream)
            return stream

        sd.InputStream.side_effect = input_stream
        webrtcvad.Vad.return_value.is_speech.side_effect = lambda pcm, rate: any(pcm)
        wake = Mock()
        wake.process.return_value = True
        wake.detect_bye.side_effect = [False] * (2 * len(sentence)) + [True]
        self.tts.speak.side_effect = lambda text: 3 if opened[-1].__exit__.called else None
        with patch.dict(sys.modules, sounddevice=sd, webrtcvad=webrtcvad,
                        pynput=SimpleNamespace(keyboard=keyboard)):
            session_loop(wake, self.controller)
        self.assertEqual(len(opened), 3)
        self.assertTrue(all(stream.__exit__.called for stream in opened))
        self.assertEqual(self.stt.transcribe.call_count, 2)
        self.assertEqual(self.tts.speak.call_count, 3)
        self.assertEqual(self.output.getvalue().count("[TIMING]"), 2)
        self.assertFalse(self.llm.history)
        keyboard.Listener.assert_called_once()
