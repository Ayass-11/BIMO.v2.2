# Model
LLM_MODEL = "llama3.1:8b"
LOCAL_MODELS = ("llama3.1:8b", "qwen3.5:4b")
LLM_HOST = "http://localhost:11434"
LLM_MAX_HISTORY = 20

# STT
STT_MODEL_SIZE = "base"
STT_DEVICE = "cpu"
STT_COMPUTE_TYPE = "int8"
STT_LANGUAGE = "en"

# TTS
TTS_VOICE = "af_heart"
TTS_SPEED = 1.1
TTS_LANG = "a"
TTS_SAMPLE_RATE = 24000

# Audio
AUDIO_SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
AUDIO_MIN_SECONDS = 0.5  # manual push-to-talk
AUDIO_MAX_SECONDS = 30  # discard overlong requests, never act on a fragment
SPEECH_PRE_ROLL_MS = 240
SPEECH_MIN_VOICED_MS = 220  # WebRTC can flag a brief click for over 100 ms
SPEECH_START_GAP_MS = 120  # reset weak starts only, never interrupt confirmed speech
SPEECH_END_SILENCE_MS = 720
SPEECH_TAIL_MS = 160  # keep a little audio after the last voiced frame

# Wake Word
WAKE_WORD_MODEL = "models/wakeword/hey_bee_mo.onnx"
WAKE_WORD_THRESHOLD = 0.8

BYE_WORD_MODEL = "models/wakeword/bye_bee_mo.onnx"
BYE_WORD_THRESHOLD = 0.8
