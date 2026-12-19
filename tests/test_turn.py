import math
import unittest
from unittest.mock import patch

import numpy as np

from app.turn import BLOCK_SAMPLES, FRAME_SAMPLES, CaptureError, TurnBuffer
from config.settings import AUDIO_SAMPLE_RATE, SPEECH_END_SILENCE_MS, SPEECH_PRE_ROLL_MS


def block(*values):
    """One input block. Each value tags one 20 ms frame."""
    return np.repeat(np.asarray(values or [0] * 4, dtype=np.int16), FRAME_SAMPLES)


class MarkerVAD:
    """Only marker 1 denotes speech. Other values track which audio survived."""

    def __init__(self):
        self.calls = 0

    def is_speech(self, pcm, sample_rate):
        if sample_rate != 16000 or len(pcm) != 640:
            raise AssertionError("Wrong PCM format")
        self.calls += 1
        return pcm[0] == 1


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.vad = MarkerVAD()
        self.turn = TurnBuffer(self.vad)
        self.now = 0

    def feed(self, data):
        self.now += BLOCK_SAMPLES / AUDIO_SAMPLE_RATE
        return self.turn.feed(data, self.now)

    def finish(self):
        for _ in range(100):
            result = self.feed(block())
            if result is not None:
                return result
        self.fail("Turn did not finish")

    def test_every_quarter_is_scanned_in_order(self):
        for quarter in range(4):
            with self.subTest(quarter=quarter):
                vad = MarkerVAD()
                turn = TurnBuffer(vad)
                tags = [0, 0, 0, 0]
                tags[quarter] = 1
                for i in range(12):
                    self.assertIsNone(turn.feed(block(*tags), (i + 1) * 0.08))
                self.assertEqual(vad.calls, 48)
                trailing_ms = (3 - quarter) * 20
                for i in range(math.ceil((SPEECH_END_SILENCE_MS - trailing_ms) / 80)):
                    result = turn.feed(block(), 0.96 + (i + 1) * 0.08)
                self.assertIsNotNone(result)
                self.assertEqual(np.count_nonzero(result.audio), 12 * FRAME_SAMPLES)
                self.assertAlmostEqual(result.ended_at, 0.96 - (3 - quarter) * 0.02)

    def test_one_minute_idle_retains_only_pre_roll_and_all_speech(self):
        for _ in range(747):
            self.assertIsNone(self.feed(block(9, 9, 9, 9)))
        for _ in range(3):
            self.feed(block(2, 2, 2, 2))
        self.assertEqual(len(self.turn.pre_roll) * 20, SPEECH_PRE_ROLL_MS)
        self.assertFalse(self.turn.frames)
        for _ in range(8):
            self.feed(block(1, 1, 1, 1))
        result = self.finish()
        self.assertAlmostEqual(result.ended_at, 60.64)
        self.assertAlmostEqual(self.now - result.ended_at, math.ceil(SPEECH_END_SILENCE_MS / 80) * 0.08)
        self.assertEqual(result.audio.dtype, np.int16)
        self.assertEqual(result.audio.shape, (16640,))  # 240 + 640 + 160 ms
        np.testing.assert_array_equal(result.audio[::320], [2] * 12 + [1] * 32 + [0] * 8)

    def test_sentence_continues_after_a_640_ms_pause(self):
        self.turn = TurnBuffer(self.vad, end_ms=720)
        for _ in range(3):
            self.feed(block(1, 1, 1, 1))
        for _ in range(8):
            self.assertIsNone(self.feed(block()))
        self.assertIsNone(self.feed(block(0, 0, 1, 1)))
        result = self.finish()
        self.assertEqual(np.count_nonzero(result.audio), 14 * FRAME_SAMPLES)
        self.assertAlmostEqual(result.ended_at, 0.96)

    def test_short_noise_then_speech(self):
        self.feed(block(0, 1, 0, 0))
        for _ in range(math.ceil(SPEECH_END_SILENCE_MS / 80) + 1):
            self.assertIsNone(self.feed(block()))
        self.assertFalse(self.turn.frames)
        for _ in range(3):
            self.feed(block(1, 1, 1, 1))
        self.assertEqual(np.count_nonzero(self.finish().audio), 3 * BLOCK_SAMPLES)

    def test_separated_120_ms_bursts_do_not_accumulate(self):
        # Two clicks can each produce a long WebRTC hangover.
        for _ in range(10):
            self.assertIsNone(self.feed(block(1, 1, 1, 1)))
            self.assertIsNone(self.feed(block(1, 1, 0, 0)))
            self.assertIsNone(self.feed(block()))
        for _ in range(12):
            self.assertIsNone(self.feed(block()))
        self.assertFalse(self.turn.frames)

    def test_onset_inside_the_block_resetting_a_click_is_preserved(self):
        self.feed(block(1, 1, 1, 1))
        self.feed(block())
        self.feed(block(0, 0, 1, 1))
        self.feed(block(1, 1, 1, 1))
        self.feed(block(1, 1, 1, 1))
        self.feed(block(1, 0, 0, 0))
        result = self.finish()
        self.assertAlmostEqual(result.ended_at, 0.42)
        np.testing.assert_array_equal(result.audio[::FRAME_SAMPLES],
                                      [1] * 4 + [0] * 6 + [1] * 11 + [0] * 8)

    def test_continuous_signal_is_capped(self):
        with patch("app.turn.MAX_SAMPLES", 3 * BLOCK_SAMPLES):
            with self.assertRaises(CaptureError):
                for _ in range(3):
                    self.feed(block(1, 1, 1, 1))

    def test_longer_silence_setting_does_not_extend_the_saved_audio(self):
        self.turn = TurnBuffer(self.vad, end_ms=900)
        for _ in range(3):
            self.feed(block(1, 1, 1, 1))
        result = self.finish()
        self.assertAlmostEqual(result.ended_at, 0.24)
        self.assertAlmostEqual(self.now, 1.20)
        self.assertEqual(len(result.audio), 5 * BLOCK_SAMPLES)

    def test_malformed_audio_is_rejected(self):
        for audio in (np.zeros(320, np.int16), np.zeros(1280, np.float32)):
            with self.assertRaises(ValueError):
                self.feed(audio)
        with self.assertRaises(ValueError):
            TurnBuffer(self.vad, end_ms=701)
