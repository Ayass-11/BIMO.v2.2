"""Compare V2.2 and current endpoint delays using only synthetic speech, offline.

Run python3 -m tools.compare_turns with webrtcvad and FFmpeg (flite) installed.
No samples are written to disk. The clock is the number of audio samples consumed.
"""

import statistics
import subprocess
import sys

import numpy as np

from app.turn import BLOCK_SAMPLES, FRAME_SAMPLES, TurnBuffer
from config.settings import AUDIO_SAMPLE_RATE, SPEECH_TAIL_MS


def synthesize(voice, text):
    pcm = subprocess.check_output([
        "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
        f"flite=text='{text}':voice={voice}",
        "-ar", str(AUDIO_SAMPLE_RATE), "-ac", "1", "-f", "s16le", "-",
    ])
    samples = np.frombuffer(pcm, dtype="<i2")
    active = np.flatnonzero(np.abs(samples.astype(np.int32)) > 128)
    if not active.size:
        raise ValueError(f"Empty synthetic speech from {voice}")
    return samples[max(0, active[0] - FRAME_SAMPLES):active[-1] + 1]


def compare(samples, make_vad):
    old_vad = make_vad()
    old_started, old_quiet = False, 0
    turn = TurnBuffer(make_vad())
    old_ends, new_ends = [], []
    # Give both detectors over three seconds of silence to close the final turn.
    data = np.pad(samples, (0, 3 * AUDIO_SAMPLE_RATE + BLOCK_SAMPLES))
    for end in range(BLOCK_SAMPLES, len(data) + 1, BLOCK_SAMPLES):
        block = data[end - BLOCK_SAMPLES:end]
        delay_ms = (end - samples.size) * 1000 / AUDIO_SAMPLE_RATE

        # Reproduce the V2.2 decision rule, including its skipped frames.
        if old_vad.is_speech(block[:FRAME_SAMPLES].tobytes(), AUDIO_SAMPLE_RATE):
            old_started, old_quiet = True, 0
        elif old_started:
            old_quiet += 1
            if old_quiet == 25:
                old_ends.append(delay_ms)
                old_started = False

        result = turn.feed(block, end / AUDIO_SAMPLE_RATE)
        if result is not None:
            last = round((result.ended_at + SPEECH_TAIL_MS / 1000) * AUDIO_SAMPLE_RATE)
            new_ends.append((delay_ms, last - result.audio.size, last))
            turn = TurnBuffer(make_vad())
    return old_ends, new_ends


def run(make_vad):
    baseline, candidate = [], []
    cases = 0
    for voice in ("kal16", "rms", "slt", "awb"):
        first = synthesize(voice, "Could you open my project")
        second = synthesize(voice, "and run the tests please")
        phrases = {
            "short": synthesize(voice, "yes"),
            "long": synthesize(voice, "I want to try a different way to solve this problem today"),
            "pause": np.concatenate((first, np.zeros(9600, np.int16), second)),
        }
        for name, speech in phrases.items():
            for offset in range(0, BLOCK_SAMPLES, FRAME_SAMPLES):
                cases += 1
                start = AUDIO_SAMPLE_RATE + offset
                samples = np.pad(speech, (start, 0))
                old, new = compare(samples, make_vad)
                if len(old) == 1 and old[0] >= 0:
                    baseline.append(old[0])
                if len(new) == 1 and new[0][1] <= start and new[0][2] >= samples.size:
                    candidate.append(new[0][0])
                else:
                    print(f"Check {voice} {name} offset={offset}: {new}")

    for label, values in (("V2.2", baseline), ("current", candidate)):
        median = f"{statistics.median(values):.1f} ms" if values else "n/a"
        print(f"{label}: {len(values)}/{cases} complete turns, median endpoint delay {median}")
    _, false_starts = compare(np.zeros(60 * AUDIO_SAMPLE_RATE, np.int16), make_vad)
    print(f"Current triggers during 60 s of silence: {len(false_starts)}")
    return 0 if len(candidate) == cases and not false_starts else 1


if __name__ == "__main__":
    try:
        import webrtcvad

        sys.exit(run(lambda: webrtcvad.Vad(1)))
    except ImportError:
        sys.exit("Activate the BIMO environment with webrtcvad installed.")
    except (FileNotFoundError, subprocess.CalledProcessError):
        sys.exit("This optional comparison requires FFmpeg with the flite filter.")
