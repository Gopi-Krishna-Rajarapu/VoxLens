# VoxLens - Multimodal Voice AI Assistant (v2)
# ---------------------------------------------------------------------------


import base64
import hashlib
import hmac
import io
import os
import queue
import re
import threading
import uuid
import wave
from datetime import datetime, timezone

import pyttsx3
import speech_recognition as sr
import streamlit as st
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

# The Sarvam SDK is optional
# works in English using the offline pyttsx3 voice.
try:
    from sarvamai import SarvamAI
except ImportError:
    SarvamAI = None



# 1. CONFIGURATION


load_dotenv()  # reads keys from the local .env file 


API_KEY = (
    os.getenv("GOOGLE_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("API_KEY")
)

# MongoDB Atlas connection 
MONGO_URI = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
DB_NAME = os.getenv("MONGODB_DB", "voxlens")

# Sarvam AI (Indian-language text-to-speech and formal translation)
SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
SARVAM_SPEAKERS = { 
    "Girl": os.getenv("SARVAM_SPEAKER_GIRL", "priya"),
    "Boy": os.getenv("SARVAM_SPEAKER_BOY", "shubh"),
}

LANGUAGES = {
    "English": "en-IN",
    "Hindi": "hi-IN",
    "Telugu": "te-IN",
    "Tamil": "ta-IN",
    "Kannada": "kn-IN",
    "Malayalam": "ml-IN",
    "Marathi": "mr-IN",
    "Bengali": "bn-IN",
    "Gujarati": "gu-IN",
    "Punjabi": "pa-IN",
    "Odia": "od-IN",  
}

st.set_page_config(page_title="VoxLens", layout="wide")

model = (
    ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite",  # gemini-3.1-flash-lite
        api_key=API_KEY,
        temperature=0.7,  # lower temp corresponds to lower creativity
    )
    if API_KEY
    else None
)



# 2. SPEECH TO TEXT (voice input)


recognizer = sr.Recognizer()


def listen_to_speech(lang_code="en-IN"):
    """Listen on the microphone. Returns (text, error_message).
    lang_code lets you speak in Hindi, Telugu, etc. (Google recognizer language)."""
    try:
        with sr.Microphone() as source:
            recognizer.adjust_for_ambient_noise(source, duration=1)
            audio = recognizer.listen(source, timeout=8, phrase_time_limit=15)
        return recognizer.recognize_google(audio, language=lang_code), None

    except sr.WaitTimeoutError:
        return None, "No speech detected. Please try again."
    except sr.UnknownValueError:
        return None, "Sorry, I could not understand your voice."
    except sr.RequestError:
        return None, "Speech recognition service is unavailable."
    except Exception as e:
        return None, f"Voice input error: {e}"


def voice_input_button(target_key):
    """Mic button that fills the widget stored under st.session_state[target_key].

    Must be called BEFORE the widget with that key is created.
    """
    if st.button("Speak", key=f"mic_{target_key}"):
        with st.spinner("Listening..."):
            text, error = listen_to_speech(language_code)  # language chosen in sidebar
        if text:
            st.session_state[target_key] = text
        else:
            st.warning(error)



# 3. TEXT TO SPEECH - offline fallback (pyttsx3 worker thread)


FEMALE_HINTS = ("zira", "hazel", "susan", "samantha", "victoria", "karen", "female")
MALE_HINTS = ("david", "mark", "george", "daniel", "alex", "male")


def pick_voice(voices, gender):
    """Return the id of a voice matching 'Girl' or 'Boy', or None."""
    select_female = gender == "Girl"

    for voice in voices:
        
        meta = str(getattr(voice, "gender", "") or "").lower()
        if meta:
            if ("female" in meta) == select_female and ("male" in meta):
                return voice.id

    for voice in voices:
        
        name = f"{voice.name} {voice.id}".lower()
        is_female = any(h in name for h in FEMALE_HINTS)
        is_male = (not is_female) and any(h in name for h in MALE_HINTS)
        if select_female and is_female:
            return voice.id
        if not select_female and is_male:
            return voice.id

    return None


class SpeechController:
   
    def __init__(self):
        self.commands = queue.Queue()
        self.worker = threading.Thread(target=self.speech_worker, daemon=True)
        self.worker.start()

    def speak(self, text, voice_gender):
        self.commands.put(("speak", text, voice_gender))

    def stop(self):
        self.commands.put(("stop", None, None))

    def speech_worker(self):
        try:
            # Windows SAPI5 needs COM initialised in this thread
            try:
                import pythoncom
                pythoncom.CoInitialize()
            except ImportError:
                pass

            engine = pyttsx3.init()
            engine.startLoop(False)

            while True:
                try:
                    command, text, gender = self.commands.get(timeout=0.01)

                    if command == "stop":
                        engine.stop()

                    elif command == "speak":
                        engine.stop()

                        voice_id = pick_voice(engine.getProperty("voices"), gender)
                        if voice_id:
                            engine.setProperty("voice", voice_id)

                        engine.setProperty("rate", 150)
                        engine.setProperty("volume", 1.0)
                        engine.say(text)

                except queue.Empty:
                    pass

                engine.iterate()

        except Exception as e:
            print(f"Speech worker error: {e}")


@st.cache_resource  # Streamlit re-runs the script on every click
def get_speech_controller():
    return SpeechController()


speech = get_speech_controller()


def clean_for_speech(text):
    """Strip markdown symbols so they are not read out loud."""
    text = re.sub(r"```.*?```", " code block omitted. ", text, flags=re.S)
    text = re.sub(r"[*_#`>~|]", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()



# 4. SARVAM AI HELPERS (Indian-language voice + translation)


@st.cache_resource
def get_sarvam():
    """Create the Sarvam client once. None if the key/SDK is missing."""
    if SARVAM_API_KEY and SarvamAI:
        return SarvamAI(api_subscription_key=SARVAM_API_KEY)
    return None


def split_text(text, limit=450):
    """Cut long text into sentence-sized chunks.
    WHY: Sarvam's TTS and translate endpoints accept limited characters per request."""
    sentences = re.split(r"(?<=[.!?।\n])\s+", text)
    chunks, current = [], ""
    for sentence in sentences:
        if len(current) + len(sentence) + 1 <= limit:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current)
            while len(sentence) > limit:  
                chunks.append(sentence[:limit])
                sentence = sentence[limit:]
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def merge_wavs(clips):
    """Join several WAV files into one so the browser plays a single audio."""
    if len(clips) == 1:
        return clips[0]
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        for i, clip in enumerate(clips):
            with wave.open(io.BytesIO(clip), "rb") as reader:
                if i == 0:
                    writer.setparams(reader.getparams())
                writer.writeframes(reader.readframes(reader.getnframes()))
    return out.getvalue()


def sarvam_speak(text, lang_code, gender):
    """Text -> natural Indian-language speech (WAV bytes) using Sarvam Bulbul."""
    client = get_sarvam()
    clips = []
    for chunk in split_text(clean_for_speech(text), 450):
        response = client.text_to_speech.convert(
            text=chunk,
            language_code=lang_code,
            model=SARVAM_TTS_MODEL,
            speaker=SARVAM_SPEAKERS[gender],
        )
        # The API returns base64-encoded audio
        clips.extend(base64.b64decode(audio) for audio in response.audios)
    return merge_wavs(clips)


def sarvam_translate(text, target_code):
    """Formal English -> Indian language translation using Sarvam Translate."""
    client = get_sarvam()
    parts = []
    for chunk in split_text(text, 800):
        response = client.text.translate(
            input=chunk,
            source_language_code="en-IN",
            target_language_code=target_code,
            model="sarvam-translate:v1",
        )
        parts.append(response.translated_text)
    return " ".join(parts)


def speak_answer(answer):
    """Speak the reply: Sarvam (any supported language, plays in the browser)
    -> otherwise pyttsx3 (English only, plays on the host computer)."""
    if not tts_enabled or not answer:
        return

    if get_sarvam() is not None:
        try:
            with st.spinner("Generating voice..."):
                audio = sarvam_speak(answer, language_code, voice_gender)
            st.audio(audio, format="audio/wav", autoplay=True)
            return
        except Exception as e:
            st.warning(f"Sarvam voice failed: {e}")

    if language_code == "en-IN":
        speech.speak(clean_for_speech(answer), voice_gender)
    else:
        st.info("Add SARVAM_API_KEY to your .env to hear replies in this language.")



# 5. DATABASE (MongoDB), AUTHENTICATION AND HISTORY


@st.cache_resource
def get_db():
    
    if not MONGO_URI:
        return None
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")  # fail fast if the URI/IP allow-list is wrong
        db = client[DB_NAME]
        # Indexes make "my chats" queries fast and keep usernames unique
        db["conversations"].create_index([("user_id", 1), ("session_id", 1), ("timestamp", 1)])
        db["users"].create_index("username", unique=True)
        return db
    except Exception as e:
        print(f"MongoDB connection error: {e}")
        return None


# ---- simple authentication
# Passwords are NEVER stored. We store a random salt + a PBKDF2 hash (stdlib only).

def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)


def register_user(username, password):
    salt = os.urandom(16)
    try:
        get_db()["users"].insert_one({
            "username": username,
            "salt": salt,
            "password_hash": hash_password(password, salt),
            "created": datetime.now(timezone.utc),
        })
        return True, None
    except DuplicateKeyError:
        return False, "That username is already taken."
    except Exception as e:
        return False, f"Could not create account: {e}"


def verify_user(username, password):
    user = get_db()["users"].find_one({"username": username})
    if not user:
        return False
    # compare_digest avoids timing attacks
    return hmac.compare_digest(user["password_hash"], hash_password(password, user["salt"]))


def login_screen():
    st.title("VoxLens")
    st.caption("Multimodal voice AI assistant - log in to keep your chat history.")

    login_tab, signup_tab = st.tabs(["Log in", "Sign up"])

    with login_tab:
        with st.form("login_form"):
            username = st.text_input("Username").strip().lower()
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Log in")
        if submitted:
            if st.session_state.failed_logins >= 5:  # basic brute-force guard
                st.error("Too many failed attempts. Refresh the page to try again.")
            elif verify_user(username, password):
                st.session_state.user_id = username
                st.session_state.failed_logins = 0
                st.rerun()
            else:
                st.session_state.failed_logins += 1
                st.error("Invalid username or password.")

    with signup_tab:
        with st.form("signup_form"):
            new_user = st.text_input("Choose a username").strip().lower()
            new_pass = st.text_input("Choose a password (min 8 characters)", type="password")
            created = st.form_submit_button("Create account")
        if created:
            if len(new_user) < 3 or len(new_pass) < 8:
                st.error("Username needs 3+ characters and password 8+ characters.")
            else:
                ok, error = register_user(new_user, new_pass)
                if ok:
                    st.session_state.user_id = new_user
                    st.rerun()
                else:
                    st.error(error)


# ---- conversation history 
# Every query below is filtered by user_id

if "session_id" not in st.session_state:
    st.session_state.session_id = uuid.uuid4().hex  # one id per chat

if "history" not in st.session_state:
    st.session_state.history = []  # list of turns for the chat on screen

if "user_id" not in st.session_state:
    st.session_state.user_id = None

if "failed_logins" not in st.session_state:
    st.session_state.failed_logins = 0


def save_turn(turn):
    db = get_db()
    if db is None:
        return
    try:
        db["conversations"].insert_one({
            **turn,
            "user_id": st.session_state.user_id,
            "session_id": st.session_state.session_id,
        })
    except Exception as e:
        print(f"MongoDB save error: {e}")


def list_sessions(limit=20):
    db = get_db()
    if db is None:
        return []
    try:
        return list(db["conversations"].aggregate([
            {"$match": {"user_id": st.session_state.user_id}},
            {"$sort": {"timestamp": 1}},
            {"$group": {
                "_id": "$session_id",
                "started": {"$first": "$timestamp"},
                "preview": {"$first": "$question"},
            }},
            {"$sort": {"started": -1}},
            {"$limit": limit},
        ]))
    except Exception as e:
        print(f"MongoDB list error: {e}")
        return []


def load_chat(session_id):
    db = get_db()
    if db is None:
        return
    try:
        turns = list(
            db["conversations"]
            .find({"user_id": st.session_state.user_id, "session_id": session_id}, {"_id": 0})
            .sort("timestamp", 1)
        )
    except Exception as e:
        print(f"MongoDB load error: {e}")
        return
    st.session_state.session_id = session_id
    st.session_state.history = turns


def new_chat():
    st.session_state.session_id = uuid.uuid4().hex
    st.session_state.history = []


def clear_conversation():
    db = get_db()
    if db is not None:
        try:
            db["conversations"].delete_many({
                "user_id": st.session_state.user_id,
                "session_id": st.session_state.session_id,
            })
        except Exception as e:
            print(f"MongoDB delete error: {e}")
    st.session_state.history = []



# 6. MODEL HELPERS (context, streaming)


def build_messages(content, reply_language, max_turns=10):
    """System instruction + previous turns (text only) + the new message.
    WHY: sending recent turns gives the model memory; the system message tells
    it which language to answer in."""
    messages = [{
        "role": "system",
        "content": (
            "You are VoxLens, a helpful multimodal voice assistant. "
            f"Always reply in {reply_language}. "
            "Keep answers clear and easy to listen to."
        ),
    }]
    for turn in st.session_state.history[-max_turns:]:
        asked = turn["question"]
        if turn.get("filename"):
            asked = f"[{turn['input_type']} file: {turn['filename']}] {asked}"
        messages.append({"role": "user", "content": asked})
        messages.append({"role": "assistant", "content": turn["answer"]})
    messages.append({"role": "user", "content": content})
    return messages


def extract_text(content):
    """Gemini may return a plain string or a list of content blocks."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "\n".join(parts)


def to_base64(uploaded_file):
    return base64.b64encode(uploaded_file.getvalue()).decode()


def stream_reply(messages):
    """Generator that yields the answer piece by piece (used by st.write_stream)."""
    for chunk in model.stream(messages):
        text = extract_text(chunk.content)
        if text:
            yield text


def ask_model(content, input_type="Text", question="", filename=None):
    """Stream the answer, optionally translate it, save it, and speak it."""
    if model is None:
        st.error("API key missing. Set GOOGLE_API_KEY in your .env file.")
        return

    # Two ways to get an Indian-language answer:
    #  (a) default: Gemini writes directly in the chosen language (streams live)
    #  (b) formal mode: Gemini writes English, Sarvam Translate converts it afterwards
    use_sarvam_translate = formal_translate and language_code != "en-IN"
    reply_language = "English" if use_sarvam_translate else language_name

    placeholder = st.empty()  # temporary area where the live stream appears
    try:
        with placeholder.container():
            with st.chat_message("assistant"):
                answer = st.write_stream(stream_reply(build_messages(content, reply_language)))
    # except Exception as e:
    #     placeholder.empty()
    #     st.error(f"Model error: {e}")
    #     return
    except Exception as e:
        import traceback

        st.error(f"Model error: {repr(e)}")
        st.code(traceback.format_exc())

    if not answer.strip():
        placeholder.empty()
        st.warning("The model returned an empty reply. Please try again.")
        return

    if use_sarvam_translate:
        try:
            with st.spinner(f"Translating to {language_name} with Sarvam..."):
                answer = sarvam_translate(answer, language_code)
        except Exception as e:
            st.warning(f"Translation failed, showing the English answer: {e}")

    placeholder.empty()  # the finished answer is shown in the history section below

    turn = {
        "input_type": input_type,
        "question": question,
        "filename": filename,
        "answer": answer,
        "language": language_name,
        "timestamp": datetime.now(timezone.utc),
    }
    st.session_state.history.append(turn)
    save_turn(turn)

    speak_answer(answer)



# 7. LOGIN GATE + SIDEBAR


if get_db() is None:
    # No database -> no accounts. Everyone is a "guest" with session-only history.
    st.session_state.user_id = "guest"

if st.session_state.user_id is None:
    login_screen()
    st.stop()  # nothing below runs until the user is logged in

with st.sidebar:
    if st.session_state.user_id != "guest":
        st.caption(f"Signed in as **{st.session_state.user_id}**")
        if st.button("Log out", use_container_width=True):
            speech.stop()
            st.session_state.user_id = None
            new_chat()
            st.rerun()
        st.markdown("---")

    st.header("Language")
    language_name = st.selectbox("Reply and speak in", list(LANGUAGES))
    language_code = LANGUAGES[language_name]
    formal_translate = st.checkbox(
        "Formal translation with Sarvam Translate",
        value=False,
        disabled=get_sarvam() is None,
        help="Gemini answers in English, then Sarvam translates it. "
             "More formal wording, but the translated text appears only after the stream ends.",
    )
    if get_sarvam() is None:
        st.caption("Add SARVAM_API_KEY to enable Indian-language voice and translation.")

    st.markdown("---")
    st.header("Voice Controls")

    tts_enabled = st.checkbox("Speak the response (Text to Speech)", value=True)
    voice_gender = st.selectbox("Voice tone", ["Girl", "Boy"])

    if st.button("Stop Speaking", use_container_width=True):
        speech.stop()  # stops the offline voice; Sarvam audio has its own player controls
        st.info("Speech stop requested.")

    st.markdown("---")
    st.header("Conversation")

    if get_db() is not None:
        st.caption("MongoDB connected - chats are saved to your account.")
    else:
        st.caption("Guest mode (no MongoDB) - history lasts only for this session.")

    if st.button("New Chat", use_container_width=True):
        speech.stop()
        new_chat()
        st.rerun()

    if st.button("Clear Conversation", use_container_width=True):
        speech.stop()
        clear_conversation()
        st.rerun()

    sessions = list_sessions()
    if sessions:
        labels = {
            s["_id"]: f"{s['started']:%d %b %H:%M} - {(s.get('preview') or '')[:30]}"
            for s in sessions
        }
        chosen = st.selectbox("Previous chats", list(labels), format_func=labels.get)
        if st.button("Load Chat", use_container_width=True):
            load_chat(chosen)
            st.rerun()



# 8. FRONTEND


st.title("Multi Model System")
st.subheader("Choose the input data format")

option = st.selectbox("Choose data type", ["Text", "Image", "Audio", "Video"])


if option == "Text":
    voice_input_button("text_query")
    text = st.text_area("Enter your Query:", key="text_query")

    if st.button("Press"):
        if text.strip():
            ask_model(text, "Text", text.strip())
        else:
            st.warning("Please type or speak a query first.")


elif option == "Image":
    image = st.file_uploader("Upload image", type=["jpg", "jpeg", "png", "webp"])
    if image:
        st.image(image)

    voice_input_button("image_question")
    question = st.text_input("Ask me anything about the uploaded image", key="image_question")

    if st.button("Press"):
        if not image:
            st.warning("Please upload an image first.")
        else:
            prompt = question or "Describe this image."
            content = [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    # format: data:<mime>;base64,<data>  (no space after "data:")
                    "image_url": f"data:{image.type};base64,{to_base64(image)}",
                },
            ]
            ask_model(content, "Image", prompt, image.name)


elif option == "Audio":
    audio = st.file_uploader("Upload Audio", type=["mp3", "wav", "m4a"])
    if audio:
        st.audio(audio)

    voice_input_button("audio_question")
    question = st.text_input("Ask me anything about this audio", key="audio_question")

    if st.button("Press for Audio"):
        if not audio:
            st.warning("Please upload an audio file first.")
        else:
            prompt = question or "Transcribe and summarise this audio."
            content = [
                {"type": "text", "text": prompt},
                {
                    "type": "media",  # audio is sent as generic media
                    "mime_type": audio.type,
                    "data": to_base64(audio),
                },
            ]
            ask_model(content, "Audio", prompt, audio.name)


elif option == "Video":
    video = st.file_uploader("Upload Video", type=["mp4", "mov", "mkv", "webm"])
    if video:
        st.video(video)

    voice_input_button("video_question")
    question = st.text_input("Ask me anything about this video", key="video_question")

    if st.button("Press for Video"):
        if not video:
            st.warning("Please upload a video first.")
        else:
            prompt = question or "Describe what happens in this video."
            content = [
                {"type": "text", "text": prompt},
                {
                    "type": "media",
                    "mime_type": video.type,
                    "data": to_base64(video),
                },
            ]
            ask_model(content, "Video", prompt, video.name)



# 9. CONVERSATION HISTORY

st.markdown("---")
st.subheader("Conversation History")

if not st.session_state.history:
    st.info("No messages yet. Ask something using text, voice, image, audio or video.")

for turn in st.session_state.history:
    with st.chat_message("user"):
        if turn.get("filename"):
            st.caption(f"{turn['input_type']}: {turn['filename']}")
        st.write(turn["question"])
    with st.chat_message("assistant"):
        if turn.get("language"):
            st.caption(turn["language"])
        st.write(turn["answer"])