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
- **Local memory:** Learns your conversational style and picks up everyday preferences, projects and plans as you talk. Review or remove notes with `--review`. Use `--private` to skip both reading and writing saved memory.
- **Adaptive conversation style:** Starts with gentle humor and can match friendly banter as the conversation develops. Asking for a candid opinion, quiet or a listening ear takes priority over past banter.
- **Configurable behavior:** Model, language, voice, audio, and wake-word settings are managed in `config/settings.py`.

The current implementation is focused on **English** conversations.

The [voice loop test guide](docs/voice_loop.md) covers local setup, an offline comparison with V2.2 and how to measure the time to first playback. The voice loop is still half-duplex. Wait for playback to finish before speaking again.

## Tech stack

| Component | Technology | Purpose |
| --- | --- | --- |
| Programming language | Python | Application logic and orchestration |
| Speech-to-text | faster-whisper (Whisper) | Transcribes microphone input |
| Language model | Llama 3.1 8B by default, optional Qwen 3.5 4B | Generates responses via local Ollama |
| Text-to-speech | Kokoro TTS, Heart | Produces spoken responses |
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

The humor switches have local spoken acknowledgments. Ending the session clears the conversation, pending note and temporary humor setting. Style scores and saved notes survive restarts.

## Local memory

Talk normally. For example, “I love climbing, but I'm terrible at it” can leave one note, `I enjoy climbing`. BIMO continues the conversation without asking for a command. You can use hands-free mode or SPACE. Automatic notes are committed after successful playback.

“I'm making a game in Godot, and I want to add multiplayer” can produce two notes in one turn. The panel labels current work as **Çalışma** and future goals as **Plan**. In a new session, try “What am I working on?” and “What are my plans?” A matching goal can become current work in the same row. BIMO also recognizes short answers in context, such as “A game in Godot” right after BIMO asks what you are building.

An idea can change over several sessions. “I'm thinking of making a cooking game” starts as **Fikir**, separate from plans. “We started building it in Godot” can promote it to work. “We've switched from Godot to Unity for the cooking game” changes the tool in the same row. “We put it on hold” moves it to **Beklemede**. Finished and abandoned projects appear as **Bitti** and **Vazgeçildi**. Ask about paused or completed work directly. BIMO resolves “it” only from an unambiguous project in the preceding completed turn. Two projects with the same description can still be hard to distinguish.

Automatic summaries use a limited English vocabulary. For indirect wording, the same local Ollama call that produces the reply can select a status or skip the note. BIMO can miss or misclassify descriptions. A plan does not schedule a reminder.

In a hands-free session, a new phrase such as “a weather station” can trigger one spoken question. Only a short, literal phrase from the speaker is eligible. The model cannot supply a new label. The proposal stays in memory until the next turn, for at most 60 seconds of eligibility. Say “Yes” to approve or “No” to decline. Changes to these **Onaylı** notes also need consent. SPACE does not propose new phrases. Use `--private` around other speakers.

To check your installed model with synthetic text and a temporary database, run `python3 -m tools.check_memory`. It uses no microphone, speech models or personal profile. Read the spoken-style replies as well as the checks. A correct paraphrase may miss a keyword.

Run `python3 -m app.main --memory-debug` to see counts without displaying your speech. Check for `Memory: auto` on startup. Before a response, `recalled` counts notes supplied to the model and `candidates` counts possible notes. After playback, `selected` counts chosen notes and `saved` counts inserts or updates. A repeated note can show `selected=1 saved=0`. A full profile, a protected note or a deletion during the turn can also prevent a write.

Open a second terminal in the project with the same Python environment and run `python3 -m app.main --review`. The list refreshes while BIMO runs. Select a note with **↑/↓**, press **D**, then **Enter** to delete or **Esc** to cancel. **Q** closes the panel. Deleting a note clears the active chat history before the next model request. A reply already in progress may finish. Mentioning the preference again in a later turn can teach it again.

An updated favorite replaces an automatic entry in that category. Previously approved notes keep their IDs and cannot be overwritten automatically. The database holds up to 80 notes of 160 characters each plus three bounded scores for brevity, casual language and humor. Scores come from patterns in completed turns. Up to three matching notes, including a previously approved name if present, can accompany a local model request.

The Linux file `~/.local/share/bimo/memory.sqlite3` is outside the repository. The directory and file use owner-only permissions (0700 and 0600). The database is unencrypted. There is no speaker verification. Other people near the microphone may trigger or hear personal responses, so use private mode around others. Avoid secrets. `--show-text` also exposes speech in terminal scrollback.

| Command | Effect |
| --- | --- |
| `python3 -m app.main --private` | Run without accessing the profile. Current-session chat still works. |
| `python3 -m app.main --review` | Open the live memory panel in a second terminal. |
| `python3 -m app.main --memories` | Print notes, their source, IDs and style scores once. |
| `python3 -m app.main --confirm-memory` | Use the earlier spoken approval flow for this run. Style scores still update. |
| `python3 -m app.main --forget 3` | Delete note 3. Use an ID from your list. |
| `python3 -m app.main --reset-style` | Reset style scores and keep notes. |
| `python3 -m app.main --clear-memory` | Clear both after typing `DELETE`. |

The panel and management commands do not open the microphone. In the optional `--confirm-memory` mode, use a hands-free session and say “Save it” as the next reply within 60 seconds to approve a proposed note, or “Cancel” to skip it.

## Optional model comparison

Llama stays the default. To compare it with [Qwen 3.5 4B](https://ollama.com/library/qwen3.5:4b), install the alternative once. The comparison uses fixed prompts and no personal notes, microphones or audio models.

```bash
ollama pull qwen3.5:4b
python3 -m tools.compare_models
python3 -m app.main --model qwen3.5:4b --warmup
```

The tool prints each answer and elapsed time after one warm-up per model. It measures a complete text response, excluding voice capture and playback. Compare tone and correctness too. Qwen runs with `think=False` for speech. The selection applies only to that run.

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
│   ├── memory.py         # SQLite notes and bounded style scores
│   ├── learning.py       # Everyday preferences and bounded note selection
│   ├── activities.py     # Grounded activity labels and tools
│   ├── projects.py       # Project state, corrections and consent candidates
│   ├── recall.py         # Management requests and optional spoken consent
│   ├── review.py         # Live local memory panel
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

**Planned / under development:** improved conversational flow, more flexible personality customization and speaker verification. Multilingual support, vision, web access, and computer control are **not** part of the current working version.

BIMO is an evolving personal learning and development project, not a production-ready assistant.
