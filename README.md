# FocusFlow AI

FocusFlow AI is a Streamlit study planner for university students. It plans study tasks against deadlines and
helps students revise from their own lecture notes: a lecture PDF can be turned into a summary, a practice quiz
and flashcards, and an AI study chat answers questions using the uploaded notes.

It is an enhanced version of the open-source **AI Study Planner** by Darshan G K
(<https://github.com/imDarshanGK/AI-Study-Planner>, MIT licence), developed by Group 03.F for the
CN7021 Advanced Software Engineering module at the University of East London.

## What was added to the original project

| Area | Original AI Study Planner | FocusFlow AI |
| --- | --- | --- |
| Accounts | none – one shared database | register / log in, PBKDF2-HMAC-SHA256 password hashing, one study database per student |
| Sessions | none | optional "Keep me signed in" token (only its SHA-256 hash is stored; 30-day expiry, 14-day idle limit) |
| Lecture notes | none | PDF upload and text extraction with PyMuPDF |
| AI study tools | none | Gemini summary, multiple-choice quiz and flashcards, with validation of the AI output |
| AI study chat | none | chat that uses the uploaded notes and the last 10 messages; conversations are saved per student |
| Tasks | add and complete | add, edit, delete (with confirmation) and complete |
| Testing | none | 45 automated pytest tests, GitHub Actions workflow, browser system tests |

The planning algorithms in `ai_engine.py` and `scheduler.py` are unchanged from the original project.

## Project structure

| File | Purpose |
| --- | --- |
| `app_problem.py` | Streamlit user interface: log-in, page router and the eight pages (entry point) |
| `style.css` | design system (light and dark themes) |
| `auth.py` | student accounts and password hashing (`user_accounts.sqlite3`) |
| `app_store.py` | remember-me sessions and saved chat conversations (`focusflow_appdata.sqlite3`) |
| `db.py` | tasks, study logs, settings and analytics queries (`user_data/<user_id>/study_planner.db`) |
| `ai_engine.py` | priority score (heuristic + LinearRegression) and completion risk (RandomForest) – inherited |
| `scheduler.py` | daily timetable and weekly action plan – inherited |
| `notes_ai.py` | Gemini calls for summary, quiz, flashcards and chat |
| `tests/` | pytest suite (`conftest.py`, `test_planning.py`, `test_data_and_security.py`, `test_ai_notes.py`) |
| `.github/workflows/tests.yml` | runs the tests and radon metrics on every push and pull request |
| `render.yaml` | Render.com deployment settings |

## Running the app

Full step-by-step instructions are in [README_INSTALL.txt](README_INSTALL.txt). In short:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m streamlit run app_problem.py
```

The AI features need a Google Gemini API key in `.streamlit/secrets.toml`:

```toml
[gemini]
api_key = "paste-your-own-key-here"
```

This file is listed in `.gitignore` and must never be committed or shared.

## Running the tests

```bash
pip install pytest pytest-cov
python -m pytest -v --cov
```

The tests replace Gemini with a fake client, so they need no API key and no internet connection.

## Privacy

Lecture text and chat messages are sent to Google's Gemini API to generate answers; on Google's free tier,
submitted content may be used by Google to improve its services. The app shows this notice above the PDF
uploader. Do not upload personal or confidential documents.

## Licence

MIT licence – see [LICENSE](LICENSE). Copyright for the original code remains with Darshan G K.
