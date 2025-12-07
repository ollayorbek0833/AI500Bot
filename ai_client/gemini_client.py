# ai_client/gemini_client.py

import os
from google import genai
from google.genai import types

from config import GEMINI_API_KEY

# Load the API Key from environment variables (recommended practice)
# Make sure you have the GEMINI_API_KEY environment variable set.

if GEMINI_API_KEY:
    try:
        # Initialize the client
        client = genai.Client(api_key=GEMINI_API_KEY)
        print("✅ Gemini Client initialized successfully.")
    except Exception as e:
        print(f"❌ Error initializing Gemini Client: {e}")
        client = None
else:
    print("⚠️ GEMINI_API_KEY environment variable not found. Gemini functions will fail.")
    client = None


def generate_ai_chat_response(system_instruction, history, new_message, patient_id):

    if not client:
        return {"text": "Gemini client is not initialized. Cannot generate response."}

    # 1. Structure the conversation contents
    contents = [
        *history,
        types.Content(role="user", parts=[types.Part.from_text(text=new_message)])
    ]

    # 2. Define the configuration with the system instruction
    config = types.GenerateContentConfig(
        system_instruction=system_instruction
    )

    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents,
            config=config,
        )

        return {"text": response.text}

    except Exception as e:
        print(f"Gemini API Error for patient {patient_id}: {e}")
        return {"text": "I apologize, but I encountered an error. Please try responding again."}


def generate_emergency_json(system_instruction, parts, patient_id):
    if not client:
        return {"text": "Gemini client is not initialized. Cannot generate response."}
    contents = [
        types.Content(role="user", parts=parts)
    ]
    config = types.GenerateContentConfig(
        system_instruction=system_instruction
    )
    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents,
            config=config,
        )
        return {"text": response.text}
    except Exception as e:
        print(f"Gemini API Error for patient {patient_id}: {e}")
        return {"text": "I apologize, but I encountered an error. Please try again."}
