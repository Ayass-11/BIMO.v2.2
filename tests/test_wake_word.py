"""Exercise the installed wake-word package and both local models offline."""

import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np

from app.turn import BLOCK_SAMPLES
from config.settings import BYE_WORD_MODEL, WAKE_WORD_MODEL


@unittest.skipUnless(find_spec("openwakeword"), "Install requirements.txt for the ONNX test")
class WakeWordTests(unittest.TestCase):
    def test_local_detectors_ignore_silence(self):
        from app.wake_word import WakeWord

        wake = WakeWord()
        self.assertEqual(set(wake.wake_model.models), {Path(WAKE_WORD_MODEL).stem})
        self.assertEqual(set(wake.bye_model.models), {Path(BYE_WORD_MODEL).stem})

        silence = np.zeros(BLOCK_SAMPLES, dtype=np.int16)
        # Exercise predictions beyond openWakeWord's first five muted frames.
        for _ in range(12):
            self.assertFalse(wake.process(silence))
            self.assertFalse(wake.detect_bye(silence))
        wake.reset()
