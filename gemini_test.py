

import tomllib
from pathlib import Path
from google import genai

# Read the API key from our private configuration file
settings = tomllib.loads(
    Path(".streamlit/secrets.toml").read_text(encoding="utf-8")
)

api_key = settings["gemini"]["api_key"]

# Connect to Gemini
client = genai.Client(api_key=api_key)

try:
    print("Connecting to Gemini...")

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents="Reply with exactly: Gemini connection successful."
    )

    print("Gemini response:")
    print(response.text)

except Exception as error:
    print("Gemini connection failed.")
    print(type(error).__name__, error)

finally:
    client.close()
from notes_ai import generate_flashcards

sample_notes = """
The Software Development Life Cycle (SDLC) is a structured process
for planning, creating, testing, deploying and maintaining software.

Unit testing checks individual components.
Integration testing checks interactions between components.
System testing evaluates the complete application.
"""

cards = generate_flashcards(sample_notes, 5)

for number, card in enumerate(cards, start=1):
    print(f"\nFlashcard {number}")
    print("Question:", card["question"])
    print("Answer:", card["answer"])