
import json
import tomllib
from pathlib import Path
from google import genai


MODEL_NAME = "gemini-3.5-flash-lite"

# Upper limit on lecture text sent in one request, so a very large PDF cannot
# exceed the model's input limit or create unexpected API cost (defect D6).
MAX_NOTES_CHARS = 120_000


def limit_notes(lecture_text: str) -> str:
    """Return the notes unchanged, or shortened with a clear marker if too long."""
    text = lecture_text or ""
    if len(text) <= MAX_NOTES_CHARS:
        return text
    return text[:MAX_NOTES_CHARS] + "\n\n[Notes shortened: only the first part of the document was sent.]"


def get_gemini_client():
    """Create a Gemini client using the private Streamlit secret."""

    secrets_path = Path(__file__).parent / ".streamlit" / "secrets.toml"

    if not secrets_path.exists():
        raise FileNotFoundError(
            "Gemini secrets file not found: .streamlit/secrets.toml"
        )

    settings = tomllib.loads(
        secrets_path.read_text(encoding="utf-8")
    )

    api_key = settings["gemini"]["api_key"]

    return genai.Client(api_key=api_key)


def generate_summary(lecture_text):
    """Summarise uploaded university lecture notes."""

    if not lecture_text or not lecture_text.strip():
        raise ValueError("Please provide lecture notes first.")

    client = get_gemini_client()

    try:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=f"""
You are FocusFlow AI, a university study assistant.

Analyse these lecture notes and produce:

1. A clear summary in simple academic language.
2. The most important concepts.
3. Key definitions.
4. Important points students should remember.
5. Five useful revision tips.

Only use information supported by the lecture notes.
Do not invent facts.

LECTURE NOTES:
{limit_notes(lecture_text)}
"""
        )

        return response.text or "No summary was generated."

    finally:
        client.close()


def generate_quiz(lecture_text, number_of_questions=5):
    """Generate multiple-choice questions from lecture notes."""

    if not lecture_text or not lecture_text.strip():
        raise ValueError("Please provide lecture notes first.")

    number_of_questions = max(1, min(int(number_of_questions), 20))

    client = get_gemini_client()

    try:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=f"""
Create exactly {number_of_questions} multiple-choice questions
based ONLY on the lecture notes below.

Return valid JSON with this structure:

{{
  "questions": [
    {{
      "question": "Question text",
      "options": {{
        "A": "First option",
        "B": "Second option",
        "C": "Third option",
        "D": "Fourth option"
      }},
      "correct_answer": "A",
      "explanation": "Explanation based on the notes"
    }}
  ]
}}

Rules:
- Exactly four options per question.
- Only one correct answer.
- correct_answer must be A, B, C or D.
- Do not invent information.
- Return JSON only.

LECTURE NOTES:
{limit_notes(lecture_text)}
""",
            config={"response_mime_type": "application/json"}
        )

        quiz_data = json.loads(response.text)
        questions = quiz_data.get("questions", [])

        if not questions:
            raise ValueError("Gemini did not return any quiz questions.")

        return questions

    finally:
        client.close()


def generate_flashcards(lecture_text, number_of_cards=5):
    """Generate revision flashcards from lecture notes."""

    if not lecture_text or not lecture_text.strip():
        raise ValueError("Please provide lecture notes first.")

    number_of_cards = max(1, min(int(number_of_cards), 20))

    client = get_gemini_client()

    try:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=f"""
Create exactly {number_of_cards} revision flashcards
based ONLY on the lecture notes.

Return valid JSON:

{{
  "flashcards": [
    {{
      "question": "A revision question",
      "answer": "A clear answer"
    }}
  ]
}}

Rules:
- Questions must test important concepts.
- Answers must be concise and accurate.
- Do not add unsupported information.
- Return JSON only.

LECTURE NOTES:
{limit_notes(lecture_text)}
""",
            config={"response_mime_type": "application/json"}
        )

        data = json.loads(response.text)
        cards = data.get("flashcards", [])

        if not cards:
            raise ValueError("Gemini did not return any flashcards.")

        return cards

    finally:
        client.close()


def generate_chat_response(
    message,
    lecture_text="",
    chat_history=None
):
    """Generate a conversational AI study assistant response."""

    if not message or not message.strip():
        return "Please enter a question so I can help."

    history_text = ""

    if chat_history:
        for item in chat_history[-10:]:
            role = item.get("role", "user")
            content = item.get("content", "")
            history_text += f"\n{role.upper()}: {content}"

    notes_context = (
        limit_notes(lecture_text.strip())
        if lecture_text and lecture_text.strip()
        else "No lecture notes have been uploaded."
    )

    prompt = f"""
You are FocusFlow AI, a friendly university study assistant.

Help students:
- Understand difficult academic concepts.
- Explain their lecture notes.
- Organise assignments and revision.
- Develop realistic study plans.
- Prepare for quizzes and examinations.
- Improve their study habits.

IMPORTANT:
- Prioritise uploaded lecture notes when relevant.
- Never pretend information is in the notes when it is not.
- Clearly identify missing information.
- Never invent assignment requirements or deadlines.
- Explain concepts rather than encouraging academic dishonesty.
- Be friendly, supportive and concise.

STUDENT LECTURE NOTES:
{notes_context}

PREVIOUS CONVERSATION:
{history_text}

STUDENT'S MESSAGE:
{message}

Your response:
"""

    client = get_gemini_client()

    try:
        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=prompt
        )

        return (
            response.text
            or "I'm sorry, I couldn't generate a response. Please try again."
        )

    finally:
        client.close()
