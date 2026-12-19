# BIMO.v2.2

**BIMO** is a locally running, voice-based AI companion built with Python. It combines speech recognition, a local language model, and speech synthesis to support spoken conversations without cloud inference.

BIMO is a personal project focused on building a modular voice interaction system. After the required models have been downloaded, its conversation pipeline can run locally without an internet connection.

## Features

- **Wake-word activation:** Say **"Hey BIMO"** to start a hands-free conversation session.
- **Voice-controlled session ending:** Say **"Bye BIMO"** to end the active session.
- **Push-to-talk:** Hold **SPACE** to record a single manual request.
- **Speech and silence detection:** Uses WebRTC Voice Activity Detection (VAD) to detect speech and identify pauses.
- **Local speech-to-speech pipeline:** Transcribes speech, generates a response, and speaks it aloud.
- **Session-based conversation history:** Keeps recent messages in context during an active session (not saved across restarts).
- **Adaptive conversation style:** Starts with gentle humor and can match friendly banter as the conversation develops. Serious topics and requests for quiet take priority.
- **Configurable behavior:** Model, language, voice, audio, and wake-word settings are managed in `config/settings.py`.

The current implementation is focused on **English** conversations.

The [voice loop test guide](docs/voice_loop.md) covers local setup, an offline comparison with V2.2 and how to measure the time to first playback. The voice loop is still half-duplex. Wait for playback to finish before speaking again.

## Tech stack

| Component | Technology | Purpose |
| --- | --- | --- |
| Programming language | Python | Application logic and orchestration |
| Speech-to-text | faster-whisper (Whisper) | Transcribes microphone input |
| Language model | Llama 3.1 8B via Ollama | Generates conversational responses locally |
| Text-to-speech | Kokoro TTS | Produces spoken responses |
| Wake-word detection | openWakeWord | Detects "Hey BIMO" and "Bye BIMO" |
| Voice activity detection | WebRTC VAD | Detects speech and silence |
| Audio and input | sounddevice, NumPy, pynput | Audio capture/playback and keyboard input |

## How it works

```text
Microphone
    |
    +--> "Hey BIMO" (wake word) --> Conversation session
    |                                  |
    |                             Speech detection (VAD)
    |                                  |
    +--> SPACE (push-to-talk) ---------+
                                       |
                              Whisper (speech-to-text)
                                       |
                              Ollama / Llama 3.1 8B
                                       |
                              Kokoro (text-to-speech)
                                       |
                                    Speaker
```

The application separates input handling, session management, speech recognition, language model interaction, and speech synthesis into individual modules.

## Getting started

### Requirements

- Linux environment (developed on Linux Mint)
- Python 3.10–3.12 and `venv` (tested on Python 3.12)
- Working microphone and audio output
- [Ollama](https://ollama.com/) installed and running
- Internet access for the **initial** installation and model downloads

### 1. Clone the repository

```bash
git clone --branch dev/voice-loop https://github.com/Ayass-11/BIMO.v2.2.git
cd BIMO.v2.2
```

### 2. Create a Python virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Use a fresh environment on this branch. The older `webrtcvad` package and `webrtcvad-wheels` provide the same import. Installing both in one environment can break the import.

### 3. Install Python dependencies

```bash
python3 -m pip install -r requirements.txt
python3 -m pip check
```

Re-run these commands in the active virtual environment after updating an older checkout. The spaCy plugin loaded by Kokoro requires `torch.jit.script`, which [PyTorch 2.16 removed](https://github.com/pytorch/pytorch/releases/tag/v2.16.0). The requirements select PyTorch 2.15 on Python 3.11 and 3.12.

### 4. Install Linux audio/speech dependencies

For Ubuntu/Linux Mint-based systems:

```bash
sudo apt install espeak-ng alsa-utils libportaudio2
```

Additional system audio packages may be required depending on your Linux installation.

### 5. Prepare the local language model

```bash
ollama show llama3.1:8b >/dev/null || ollama pull llama3.1:8b
```

Make sure Ollama is running before starting BIMO. The pinned openWakeWord 0.4.0 package includes the ONNX feature extractors. Both BIMO detectors are in `models/wakeword/`. To test them without a microphone or network access, run `python3 -m unittest tests.test_wake_word -v` after installing the dependencies. Whisper and Kokoro may download their models on first use.

### 6. Start BIMO

From the repository root:

```bash
python3 -m app.main
```

For a sound check, run `python3 -m app.main --warmup`. BIMO loads Whisper, plays a fixed sentence through Kokoro, then opens the microphone. Wait for `[BIMO] Ready.` before saying “Hey BIMO”. The sound check uses no chat history and makes no request to Ollama.

BIMO hides transcripts and responses in its normal terminal output. Add `--show-text` to display them. Press **Ctrl+C** to stop and see the time to first playback for the first successful turn and the median for up to 100 subsequent turns.

## Usage

| Action | How to use |
| --- | --- |
| Start a hands-free session | Say **"Hey BIMO"** |
| Speak during the session | Talk normally; speech/silence detection handles turns |
| Ask for a serious tone until you switch back | Say **"No jokes"** on its own |
| Allow humor again | Say **"Jokes are fine"** on its own |
| End the session | Say **"Bye BIMO"** |
| Send one manual voice request | Hold **SPACE**, speak, and release |

These two phrases have local spoken acknowledgments. Other replies come from the same Ollama model. BIMO uses the current conversation to guide its tone. A clear reaction like "That was funny" gives it more room to tease for the next few turns. Ending the session clears this feedback and the humor setting. BIMO does not save a personality profile or train the model.

## Project structure

```text
BIMO.v2.2/
├── app/
│   ├── main.py           # Entry point and trigger handling
│   ├── input_handler.py  # Microphone and keyboard input
│   ├── turn.py           # Speech boundaries and bounded audio buffer
│   ├── wake_word.py      # Wake-word models and detection
│   ├── session.py        # Hands-free conversation sessions
│   ├── controller.py     # STT -> LLM -> TTS orchestration
│   ├── stt.py            # Speech-to-text
│   ├── llm.py            # Local LLM and session history
│   ├── personality.py    # Spoken style and humor controls
│   ├── tts.py            # Speech synthesis
│   └── state.py          # Application states
├── config/
│   └── settings.py       # Centralized configuration
├── models/
│   └── wakeword/         # Wake-word model files
├── requirements.txt
└── README.md
```

*The tree highlights the main application files rather than every directory in the repository.*

## Current status and roadmap

**Available in the current code:** local voice conversation, wake-word activation, push-to-talk, voice activity detection, session ending by voice, and in-session conversation context.

**Planned / under development:** improved conversational flow, more flexible personality customization, and persistent memory across sessions. Multilingual support, vision, web access, and computer control are **not** part of the current working version.

BIMO is an evolving personal learning and development project, not a production-ready assistant.
