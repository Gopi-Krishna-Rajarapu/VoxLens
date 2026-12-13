import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

API_KEY = (
    os.getenv("GOOGLE_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or os.getenv("API_KEY")
)

model = ChatGoogleGenerativeAI(
    model="gemini-3.1-flash-lite",
    api_key=API_KEY,
    temperature=0.2
)

response = model.invoke("Say hello in one sentence.")

print(response.content)