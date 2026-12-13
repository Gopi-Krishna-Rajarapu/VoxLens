
# 🎙️ VoxLens

**A voice-first, multimodal AI assistant. Ask with text, voice, images, audio or video, and get streamed answers in English or 10 Indian languages, spoken aloud.**

---
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B.svg)](https://streamlit.io/)
[![Gemini](https://img.shields.io/badge/LLM-Google%20Gemini-4285F4.svg)](https://ai.google.dev/)
[![MongoDB](https://img.shields.io/badge/DB-MongoDB-47A248.svg)](https://www.mongodb.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Demo Video](#demo) · [Report a Bug](../../issues) · [Request a Feature](../../issues)

![VoxLens demo](assets/demo.gif)

</div>

---

## Table of Contents
- [Overview](#overview)
- [Demo](#demo)
- [Features](#features)
- [Screenshots](#screenshots)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Usage](#usage)
- [Data and Privacy](#data-and-privacy)
- [Deployment](#deployment)
- [Known Limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)
- [Author](#author)

## Overview

Most chatbots are text-only and English-first. **VoxLens** combines an LLM, speech recognition, text-to-speech, a database and user accounts in a single Streamlit app:

- **One interface for every input:** text, microphone, image, audio and video, all analysed by Google Gemini.
- **Indian-language support:** replies in written and spoken form in 10 Indian languages through Sarvam AI.
- **Live streaming:** answers appear word by word instead of after a long wait.
- **Private history:** each user's chats are saved in MongoDB and can be reloaded later.

For a detailed code walkthrough and the reasoning behind each design decision, see [EXPLANATION.md](EXPLANATION.md).

## Demo

<!-- Option A: GIF stored in the repo (best for short clips, under ~10 MB) -->
![Demo GIF](assets/demo.gif)

<!-- Option B: full video. Drag an .mp4 into the GitHub editor and paste the generated link here, or use a YouTube link: -->
▶️ [Watch the full walkthrough](https://YOUR-VIDEO-LINK)

## Features

| Area | Details |
|---|---|
| Multimodal input | Text, image (jpg, png, webp), audio (mp3, wav, m4a), video (mp4, mov, mkv, webm) |
| Voice input | Speak your question in the language you choose (SpeechRecognition) |
| Streaming answers | Live output using `model.stream()` and `st.write_stream` |
| 11 languages | English, Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia |
| Spoken replies | Sarvam Bulbul voices (play in the browser), with offline pyttsx3 as an English fallback |
| Formal translation mode | Optional: Gemini answers in English, then Sarvam Translate converts it |
| Voice options | Speech on/off, Girl/Boy voice, Stop Speaking |
| User accounts | Sign up and log in; passwords are salted and hashed (PBKDF2-SHA256) |
| Chat history | Context from the last 10 turns is sent to the model; chats can be started, cleared and reloaded |
| Graceful fallback | No MongoDB: guest mode. No Sarvam key: English with the offline voice |

## Screenshots

| Login / Sign up | Text query (streaming answer) |
|:---:|:---:|
| ![Login](assets/screenshot-login.png) | ![Text](assets/screenshot-text.png) |

| Image analysis | Audio / Video analysis |
|:---:|:---:|
| ![Image](assets/screenshot-image.png) | ![Video](assets/screenshot-video.png) |

| Language and voice sidebar | Previous chats |
|:---:|:---:|
| ![Sidebar](assets/screenshot-sidebar.png) | ![History](assets/screenshot-history.png) |

## Tech Stack

| Area | Tools |
|---|---|
| Language | Python 3.10+ |
| UI | Streamlit |
| LLM | Google Gemini via LangChain (`langchain-google-genai`) |
| Speech to text | SpeechRecognition (Google recognizer) |
| Text to speech | Sarvam AI Bulbul, pyttsx3 (offline fallback) |
| Translation | Sarvam Translate |
| Database | MongoDB Atlas (PyMongo) |
| Config | python-dotenv |

## Architecture

```
 mic / text / file upload
          |
          v
   Streamlit UI --(login gate: MongoDB users)--> per-user session
          |
          v
 LangChain -> Gemini (streaming) --> live answer on screen
          |                               |
          |                 +-------------+--------------+
          v                 v                            v
 SpeechRecognition   Sarvam Translate (optional)    MongoDB conversations
 (voice -> text)     Sarvam Bulbul / pyttsx3        (user_id, session_id, turns)
                     (answer -> speech)
```

**Request flow:** login → type or speak → `ask_model()` → `build_messages()` (system prompt + last 10 turns + new input) → Gemini streams the reply → optional Sarvam translation → turn saved to MongoDB → answer spoken.

## Project Structure

```
VoxLens/
├── assets/               # screenshots and demo GIF used in this README
├── multimodel.py         # the whole Streamlit app
├── test_gemini.py        # quick check that your Gemini key works
├── requirements.txt      # dependencies, each with a comment
├── .env.example          # template for your keys (copy to .env)
├── .gitignore            # keeps .env and venv out of git
├── README.md
└── EXPLANATION.md        # code walkthrough and design decisions
```

## Getting Started

### Prerequisites
- Python 3.10 or newer
- A [Google Gemini API key](https://aistudio.google.com/)
- Optional: a MongoDB Atlas connection string and a Sarvam AI key

### Installation

```bash
# 1. Clone
git clone https://github.com/<your-username>/VoxLens.git
cd VoxLens

# 2. Virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux

# 3. Dependencies
pip install -r requirements.txt
```

If `pyaudio` fails to install: on Windows run `pip install pipwin && pipwin install pyaudio`; on macOS run `brew install portaudio` first; on Ubuntu run `sudo apt install portaudio19-dev` first.

## Configuration

Copy `.env.example` to `.env` and fill in your keys:

| Variable | Required | Purpose |
|---|---|---|
| `GOOGLE_API_KEY` | Yes | Gemini API key (`GEMINI_API_KEY` or `API_KEY` also work) |
| `MONGODB_URI` | No | Atlas connection string; enables login and saved history |
| `MONGODB_DB` | No | Database name (default `voxlens`) |
| `SARVAM_API_KEY` | No | Indian-language voice and translation |
| `SARVAM_TTS_MODEL` | No | TTS model (default `bulbul:v3`) |
| `SARVAM_SPEAKER_GIRL` / `SARVAM_SPEAKER_BOY` | No | Voice names (defaults `priya` / `shubh`) |

In MongoDB Atlas, create a database user and add your IP address under **Network Access**. **Never commit your `.env` file.**

## Usage

```bash
streamlit run multimodel.py
```

1. Create an account or log in (without MongoDB you enter as a guest).
2. Choose the reply language and voice in the sidebar.
3. Pick a data type (Text, Image, Audio or Video), type your question or press **Speak**, then press the send button.
4. Watch the answer stream in; it is then saved and read aloud.
5. Use **New Chat**, **Clear Conversation** or **Previous chats → Load Chat** to manage conversations.

## Data and Privacy

**Stored in MongoDB**

| Collection | Fields |
|---|---|
| `users` | `username` (unique), `salt`, `password_hash` (PBKDF2-SHA256, 200,000 iterations), `created` |
| `conversations` | `user_id`, `session_id`, `input_type`, `question`, `filename`, `answer`, `language`, `timestamp` |

Uploaded files, microphone audio and generated speech are **not** stored, and plain-text passwords are never stored. Every history query is filtered by `user_id`.

**Sent to external services**

| Service | Data |
|---|---|
| Google Gemini | System prompt, last 10 turns as text, and the new input (files as base64) |
| Google speech recognizer | Microphone audio, for voice input |
| Sarvam AI | Answer text for speech generation and, if enabled, translation |

## Deployment

VoxLens runs best locally. To host it:

1. Push the repo to GitHub (without `.env`).
2. On [Streamlit Community Cloud](https://share.streamlit.io), create a new app with `multimodel.py` as the main file.
3. Add your keys under **Settings → Secrets** (the same names as the `.env` variables).
4. Add a `packages.txt` file with `portaudio19-dev` and `espeak` so system libraries install.

> Microphone input and pyttsx3 use the audio devices of the machine running Streamlit, so on a hosted server they will not use the visitor's microphone or speakers. Sarvam voices play in the browser and work when hosted. Browser-based mic input is on the roadmap.

## Known Limitations

- Voice input and the offline voice are local-only (see Deployment).
- Login lasts for the browser tab session; refreshing logs you out.
- Authentication is intentionally simple (no email verification or password reset). Use a managed provider for production.
- Large videos may exceed Gemini's inline request limit.
- Google's free recognizer needs internet and may not support every language (for example Odia).
- Chats saved before accounts were added have no `user_id` and will not appear.

## Roadmap

- [ ] Browser microphone (`st.audio_input`) so voice input works when deployed
- [ ] Persistent login (cookies) or OAuth
- [ ] Gemini Files API for large videos
- [ ] Docker image and cloud deployment
- [ ] Unit tests for `split_text`, `merge_wavs`, `clean_for_speech`, `pick_voice`, `extract_text`

## Contributing

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit: `git commit -m "Add your feature"`
4. Push: `git push origin feature/your-feature`
5. Open a Pull Request

## License

Distributed under the MIT License. 

## Author

**Gopi Krishna Rajarapu**
- GitHub: [Gopi-krishna-Rajarapu](https://github.com/Gopi-Krishna-Rajarapu)
- LinkedIn: [gopi-krishna-rajarapu](https://www.llinkedin.com/in/gopi-krishna-rajarapu)

If you found this project useful, please give it a ⭐.