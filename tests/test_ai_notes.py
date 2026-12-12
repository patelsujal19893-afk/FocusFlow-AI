"""Tests for the new AI Lecture Notes Assistant (notes_ai.py, PDF extraction,
and the response validators in app_problem.py).

The Gemini API is replaced with a fake client, so these tests are fast,
free and repeatable, and they do not need an API key or a network.
"""
import json
from types import SimpleNamespace

import fitz
import pytest

import notes_ai


class FakeModels:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def generate_content(self, model, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return SimpleNamespace(text=self.text)


class FakeClient:
    def __init__(self, text):
        self.models = FakeModels(text)
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def fake_gemini(monkeypatch):
    def install(text):
        client = FakeClient(text)
        monkeypatch.setattr(notes_ai, "get_gemini_client", lambda: client)
        return client
    return install


NOTES = "COCOMO estimates effort from size in KLOC. Agile delivers in short sprints."


# ---------- PDF processing ----------

def test_pymupdf_extracts_text_from_pdf():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Lecture 3: Agile Software Engineering")
    pdf_bytes = doc.tobytes()
    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
        text = "\n".join(p.get_text("text") for p in pdf)
    assert "Agile Software Engineering" in text


def test_scanned_style_pdf_yields_no_text():
    doc = fitz.open()
    doc.new_page()  # blank page: no selectable text, like a scanned PDF
    with fitz.open(stream=doc.tobytes(), filetype="pdf") as pdf:
        text = "\n".join(p.get_text("text") for p in pdf)
    assert text.strip() == ""


# ---------- Gemini integration (mocked) ----------

def test_summary_rejects_empty_notes():
    with pytest.raises(ValueError):
        notes_ai.generate_summary("   ")


def test_summary_sends_notes_and_closes_client(fake_gemini):
    client = fake_gemini("Summary text")
    assert notes_ai.generate_summary(NOTES) == "Summary text"
    assert NOTES in client.models.calls[0]["contents"]
    assert client.closed


def test_quiz_requests_json_and_clamps_count(fake_gemini):
    payload = {"questions": [{"question": "Q", "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                              "correct_answer": "A", "explanation": "E"}]}
    client = fake_gemini(json.dumps(payload))
    questions = notes_ai.generate_quiz(NOTES, number_of_questions=99)
    call = client.models.calls[0]
    assert call["config"] == {"response_mime_type": "application/json"}
    assert "exactly 20 multiple-choice" in call["contents"]
    assert questions[0]["correct_answer"] == "A"


def test_quiz_empty_response_raises(fake_gemini):
    fake_gemini(json.dumps({"questions": []}))
    with pytest.raises(ValueError):
        notes_ai.generate_quiz(NOTES)


def test_flashcards_parsed(fake_gemini):
    fake_gemini(json.dumps({"flashcards": [{"question": "What is KLOC?", "answer": "Thousand lines of code"}]}))
    cards = notes_ai.generate_flashcards(NOTES, number_of_cards=1)
    assert cards[0]["answer"] == "Thousand lines of code"


def test_chat_uses_notes_and_last_ten_messages(fake_gemini):
    client = fake_gemini("Answer")
    history = [{"role": "user", "content": f"msg{i}"} for i in range(15)]
    assert notes_ai.generate_chat_response("Explain COCOMO", NOTES, history) == "Answer"
    prompt = client.models.calls[0]["contents"]
    assert NOTES in prompt and "msg14" in prompt and "msg4" not in prompt


def test_chat_without_notes_says_so(fake_gemini):
    client = fake_gemini("Answer")
    notes_ai.generate_chat_response("Hi", "", None)
    assert "No lecture notes have been uploaded." in client.models.calls[0]["contents"]


def test_chat_empty_message_skips_api():
    assert "Please enter a question" in notes_ai.generate_chat_response("  ")


# ---------- Response validation (defence against malformed AI output) ----------

def test_validate_quiz_drops_malformed_items(ui_helpers):
    raw = [
        {"question": "Good", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "correct_answer": "b"},
        {"question": "Missing option", "options": {"A": "1", "B": "2", "C": "3"}, "correct_answer": "A"},
        {"question": "Bad answer", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "correct_answer": "E"},
        "not a dict",
    ]
    valid = ui_helpers["validate_quiz_questions"](raw)
    assert len(valid) == 1 and valid[0]["correct_answer"] == "B"


def test_validate_quiz_all_bad_raises(ui_helpers):
    with pytest.raises(ValueError):
        ui_helpers["validate_quiz_questions"]([])


def test_score_quiz(ui_helpers):
    qs = [{"correct_answer": "A"}, {"correct_answer": "C"}, {"correct_answer": "D"}]
    assert ui_helpers["score_quiz"](qs, {0: "A", 1: "B", 2: "D"}) == 2


def test_validate_flashcards_accepts_wrapped_dict(ui_helpers):
    cards = ui_helpers["validate_flashcards"]({"flashcards": [{"question": "Q", "answer": "A"}, {"question": "", "answer": "x"}]})
    assert cards == [{"question": "Q", "answer": "A"}]


def test_very_long_notes_are_shortened(fake_gemini):
    """Defect D6: huge PDFs are cut to MAX_NOTES_CHARS before being sent."""
    client = fake_gemini("Summary")
    huge = "x" * (notes_ai.MAX_NOTES_CHARS + 5000)
    notes_ai.generate_summary(huge)
    prompt = client.models.calls[0]["contents"]
    assert "[Notes shortened" in prompt
    assert len(prompt) < len(huge)
