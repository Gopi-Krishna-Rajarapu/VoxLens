# VoxLens: Code Explanation and Design Decisions

# What it does:
#   * Understands text, images, audio and video using Google Gemini
#   * Voice input (SpeechRecognition) and spoken replies (Sarvam AI / pyttsx3)
#   * Replies in English or 10 Indian languages
#   * Streams the answer live while the model is writing it
#   * Per-user accounts (login / sign up) with chat history saved in MongoDB
#
# Sections of this file (see EXPLANATION.md for the reasoning behind each):
#   1. Configuration          5. Database, auth and history
#   2. Speech to text         6. Model helpers (streaming, translation)
#   3. Text to speech         7. Login gate + sidebar
#   4. Sarvam AI helpers      8. Frontend + conversation history
# ---------------------------------------------------------------------------

This document explains **what each part of `multimodel.py` does and why it was built that way**. Use it to understand the project, and to answer interview questions about it.


## 1. The problem and the purpose

Most chatbots are text-only and English-first. VoxLens is a **voice-first, multimodal assistant** that:

- accepts **text, voice, images, audio and video** in one interface,
- answers in **English or 10 Indian languages**, in writing and out loud,
- **streams** answers so users do not stare at a blank screen,
- keeps **private, per-user chat history** so conversations can be resumed.

It is a good portfolio project because it combines an LLM, speech, a database, authentication and a real user interface in one working product.

---

## 2. How a request flows through the app

```
1. User logs in            -> users collection (MongoDB)
2. User types or speaks    -> SpeechRecognition (language-aware)
3. User presses send       -> ask_model()
4. build_messages()        -> system prompt + last 10 turns + new input
5. model.stream()          -> Gemini streams text -> st.write_stream shows it live
6. (optional) Sarvam Translate converts English -> chosen language
7. Turn saved              -> session_state + MongoDB (with user_id)
8. speak_answer()          -> Sarvam Bulbul (browser audio) or pyttsx3 (local)
9. History section         -> redraws all turns of the chat
```

Streamlit re-runs the whole script from top to bottom on every click. That single fact explains many choices below (caching with `@st.cache_resource`, storing data in `st.session_state`, forms for login).

---

## 3. Why these technologies

### 3.1 Streamlit (UI)
- A full interface in plain Python, no HTML/JS needed, which is ideal for AI prototypes.
- Built-in widgets for file upload, audio/video preview, chat bubbles and streaming (`st.write_stream`).
- Trade-off: it re-runs the script on every interaction, so state must be managed carefully.

### 3.2 Google Gemini (the LLM), `gemini-3.1-flash-lite`
The selection was driven by one requirement: **one model that natively understands text, images, audio and video**.

| Option | Verdict |
|--------|---------|
| Gemini (Flash-Lite tier) | Multimodal in a single API, fast, low cost; fits a student/portfolio project |
| Groq-hosted `gpt-oss-120b` (used in the earlier chat project) | Excellent speed but text-only here, so it cannot read images, audio or video |
| Sarvam chat models | Strong for Indian languages but text-focused; used here for voice and translation instead |

Temperature is `0.2` so answers about uploaded media stay factual rather than creative.

### 3.3 LangChain (`langchain-google-genai`)
- Gives a standard message format (`system` / `user` / `assistant`) and a standard `.stream()` method.
- If you later switch to another provider, only the model line changes.

### 3.4 SpeechRecognition (voice input)
- A thin wrapper over several speech-to-text engines. `sr.Microphone()` uses PyAudio internally, which is why `pyaudio` is in `requirements.txt` even though the code never imports it directly (this answers the question in your original README).
- `recognize_google(audio, language=...)` accepts a language code, so users can speak Hindi, Telugu and so on.
- Trade-off: it uses the microphone of the machine running the server, and needs internet.

### 3.5 Sarvam AI (Indian-language voice and translation)
- Built specifically for Indian languages; Bulbul gives natural voices for 10 Indian languages plus English.
- **Why Sarvam for speech:** `pyttsx3` uses operating-system voices that rarely read Indian scripts well.
- **Why audio plays in the browser:** Sarvam returns audio data; `st.audio(..., autoplay=True)` plays it for the user, so it also works when the app is hosted online.
- **Two ways to get Indian-language answers**, chosen in the sidebar:
  1. *Default*: Gemini writes directly in the chosen language. The answer **streams live**.
  2. *Formal translation*: Gemini writes English, then **Sarvam Translate** converts it. More formal wording, but the translation appears only after the stream finishes (translation cannot be streamed).

### 3.5.1 pyttsx3 (offline fallback)
Works without internet or API keys, but only reliably for English and plays on the host computer. It is kept as a fallback so the app still speaks when no Sarvam key is set.

### 3.6 MongoDB (PyMongo)
- Each conversation turn is a flexible document (different input types, optional filenames), which suits a document database.
- Atlas offers a free tier and works from anywhere.
- Indexes on `(user_id, session_id, timestamp)` keep "my chats" queries fast; a unique index on `username` prevents duplicate accounts.

### 3.7 Authentication with PBKDF2 (standard library)
- Passwords are never stored. Each user gets a random **salt**, and we store the **PBKDF2-HMAC-SHA256** hash with 200,000 iterations.
- `hmac.compare_digest` is used for comparison to avoid timing attacks.
- After 5 failed attempts in a browser session, further login attempts are blocked until the page is refreshed.
- No extra libraries are needed (`bcrypt` would also be a fine choice).
- This is *simple* auth, appropriate for a portfolio project. Production apps should use a managed provider (OAuth, Auth0, Firebase Auth and similar).

### 3.8 python-dotenv
Keeps API keys in a `.env` file outside the code, so they are not pushed to GitHub (`.gitignore` blocks `.env`).

---

## 4. Code walkthrough by section

### Section 1: Configuration
Loads environment variables, defines the language list (`LANGUAGES`) and creates the Gemini `model` only if a key exists. Sarvam's SDK import is wrapped in `try/except` so the app does not crash if it is not installed.

### Section 2: Speech to text
`listen_to_speech(lang_code)` records up to 15 seconds and returns `(text, error)`. Returning a tuple (instead of an error string) is important: otherwise "could not understand" would be sent to the LLM as if the user had said it, which was a bug in the earlier project.

`voice_input_button(key)` writes the recognised text into `st.session_state[key]`. It must run **before** the text widget with that key is created, because Streamlit does not allow changing a widget's value after it has been drawn in the same run.

### Section 3: Offline text to speech
`SpeechController` runs pyttsx3 in a **dedicated thread** fed by a **queue**. Speaking blocks, and a blocked main thread would freeze the page. `@st.cache_resource` makes sure only one worker exists even though the script re-runs constantly. `pick_voice` chooses a Girl/Boy voice using voice metadata first, then well-known voice names. `clean_for_speech` removes markdown symbols so the voice does not say "asterisk asterisk".

### Section 4: Sarvam helpers
- `split_text` splits text into sentence-sized chunks, because the APIs limit characters per request.
- `sarvam_speak` converts each chunk to speech, decodes the base64 audio and `merge_wavs` joins the pieces into one WAV so the browser plays one clip.
- `sarvam_translate` translates English to the chosen language chunk by chunk.
- `speak_answer` decides how to speak: Sarvam if available, otherwise pyttsx3 for English, otherwise a hint to add the key.

### Section 5: Database, authentication, history
- `get_db()` connects once (cached), pings the server so that a wrong URI fails fast, and creates indexes. If MongoDB is unavailable it returns `None` and the app switches to **guest mode**.
- `register_user`, `verify_user`, `login_screen` implement sign-up and login using `st.form` so the app does not re-run on every keystroke.
- `save_turn`, `list_sessions`, `load_chat`, `clear_conversation` all filter by `user_id`, so one user can never read or delete another user's chats.
- `session_id` identifies one chat; a user can have many chats.

### Section 6: Model helpers
- `build_messages` creates: a **system message** (which language to answer in), the **last 10 turns** as context (this is what gives the model memory), and the new input. Older uploaded files are not re-sent, only their names, to keep requests small and cheap.
- `extract_text` handles Gemini returning either a string or a list of blocks.
- `stream_reply` is a generator that yields text chunks from `model.stream()`.
- `ask_model` ties it together: streams into a temporary `st.empty()` placeholder, optionally translates, saves the turn, then speaks. The placeholder is cleared afterwards because the finished answer is drawn by the history section; this avoids showing the same answer twice.

### Section 7: Login gate and sidebar
If there is no database, the user is a guest. Otherwise, if nobody is logged in, `login_screen()` is shown and `st.stop()` prevents the rest of the page from running. The sidebar holds language, voice, chat management and logout.

### Section 8: Frontend
Four branches (Text, Image, Audio, Video) build the message content in the format Gemini expects:
- Image: `image_url` with a `data:<mime>;base64,<data>` string.
- Audio and video: a `media` block with `mime_type` and base64 `data`.

Every branch validates that a file exists before calling the model, and uses a default prompt if the question is empty.

### Section 9: History display
Loops over `st.session_state.history` and draws each turn with `st.chat_message`.

---

## 5. Why the supporting files exist

| File | Why it is needed |
|------|------------------|
| `README.md` | First thing a recruiter or teammate reads: what it is, features, how to run it, limitations |
| `EXPLANATION.md` | Explains the reasoning, so you can defend the design in an interview |
| `requirements.txt` | Reproducible installs; each line is commented so the purpose of every dependency is clear. `pyaudio` is needed by `sr.Microphone`; `pywin32` is needed for pyttsx3's Windows voices; `pymongo[srv]` is needed for `mongodb+srv://` URIs |
| `.env.example` | Shows which keys are needed without exposing real ones |
| `.gitignore` | Prevents committing `.env` (secrets) and the virtual environment |

---

## 6. Security notes

- Secrets live in `.env`, never in code or Git. If a key is ever exposed, rotate it.
- Passwords are salted and hashed; the database never holds the real password.
- Every history query is filtered by `user_id`.
- Limits: there is no email verification, no password reset and no persistent login, and the failed-login counter resets on page refresh. These are listed as roadmap items.

---

## 7. Known limitations and how to improve

1. **Voice input is local-only.** `sr.Microphone` reads the server's microphone. For a hosted app, use `st.audio_input` (browser microphone) and transcribe the audio, for example with Sarvam speech-to-text.
2. **Login does not survive a refresh.** Add cookie-based sessions or OAuth.
3. **Large videos.** Inline base64 has size limits; use Gemini's Files API.
4. **Older chats without `user_id`** (from the previous version) do not appear for any user.
5. **Formal translation loses paragraph structure** because chunks are joined with spaces.
6. **Tests.** Add `pytest` tests for `split_text`, `merge_wavs`, `clean_for_speech`, `pick_voice` and `extract_text`.
7. **Deployment.** Containerise with Docker and deploy; keep keys in the host's secret manager.

---

## 8. Interview questions you should be ready for

**Why Gemini instead of another LLM?**
It handles text, images, audio and video natively in one API, so I did not need separate vision and speech-to-text models.

**Why stream the response?**
Perceived latency. Users see the first words quickly instead of waiting for the whole answer. In Streamlit it is a generator passed to `st.write_stream`.

**How does the model remember the conversation?**
The last 10 turns are sent as messages with every request. The database is for persistence and reloading, not for the model's memory.

**How is password storage secured?**
Random salt per user, PBKDF2-HMAC-SHA256 with 200,000 iterations, constant-time comparison; plain passwords are never stored or logged.

**How do you stop users seeing each other's data?**
Every read and delete query includes the logged-in `user_id`.

**Why a worker thread for pyttsx3?**
Speech blocks. A queue-fed thread keeps the UI responsive, and `@st.cache_resource` ensures one thread despite Streamlit re-running the script.

**What happens if MongoDB or Sarvam is down or not configured?**
The app degrades gracefully: guest mode without a database, English offline voice without Sarvam.

**What would you do next?**
Browser-based microphone, persistent login, Gemini Files API for large videos, tests and Docker deployment.