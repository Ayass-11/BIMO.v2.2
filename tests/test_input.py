import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from app.input_handler import PushToTalk, read_block, record_speech, wait_for_trigger
from app.turn import BLOCK_SAMPLES, CaptureError


def block():
    return np.ones((BLOCK_SAMPLES, 1), dtype=np.int16)


class InputTests(unittest.TestCase):
    def test_manual_press_and_release_on_different_blocks(self):
        # Press 20 ms into the first block. Release 40 ms into block eight.
        ptt = PushToTalk("space")
        stream = Mock()
        clock = [0.02]

        def read(n):
            self.assertEqual(n, BLOCK_SAMPLES)
            clock[0] += 0.08
            if stream.read.call_count == 7:
                clock[0] = 0.60
                ptt.on_release("space")
                clock[0] = 0.64
            return block(), False

        stream.read.side_effect = read
        with patch("app.input_handler.perf_counter", side_effect=lambda: clock[0]):
            ptt.on_press("space")
            clock[0] = 0.08
            ptt.on_press("space")  # OS key repeat
            ptt.on_release("other")
            result = ptt.record(stream, block().reshape(-1), 0.08)
        self.assertTrue(result.manual)
        self.assertAlmostEqual(result.ended_at, 0.60)
        self.assertEqual(result.audio.size, 9280)

    def test_quick_tap_inside_trigger_read_never_waits_for_a_second_release(self):
        keyboard, stream, wake = Mock(), Mock(), Mock()

        def tap(_):
            callbacks = keyboard.Listener.call_args.kwargs
            callbacks["on_press"](keyboard.Key.space)
            callbacks["on_release"](keyboard.Key.space)
            return block(), False

        stream.read.side_effect = tap
        keyboard.Listener.return_value = MagicMock()
        with patch("app.input_handler.perf_counter", side_effect=[0.01, 0.04, 0.08]):
            with self.assertRaisesRegex(CaptureError, "Too short"):
                wait_for_trigger(stream, wake, keyboard)
        stream.read.assert_called_once()
        wake.process.assert_not_called()
        keyboard.Listener.return_value.__exit__.assert_called_once()

    def test_overflow_never_reaches_speech_recognition(self):
        stream = Mock()
        stream.read.return_value = (block(), True)
        with self.assertRaisesRegex(CaptureError, "overflow"):
            read_block(stream)

    def test_bye_takes_priority_and_discards_partial_request(self):
        stream, wake, vad = Mock(), Mock(), Mock()
        stream.read.return_value = (block(), False)
        wake.detect_bye.side_effect = [False, True]
        self.assertIsNone(record_speech(stream, wake, vad))
        self.assertEqual(vad.is_speech.call_count, 4)
        self.assertEqual(wake.detect_bye.call_args.args[0].shape, (1280,))

    def test_manual_input_cannot_grow_without_bound(self):
        ptt = PushToTalk("space")
        ptt.pressed_at = 0.0
        with patch("app.input_handler.MAX_SAMPLES", 100):
            with self.assertRaisesRegex(CaptureError, "too long"):
                ptt.record(Mock(), block().reshape(-1), 0.08)
