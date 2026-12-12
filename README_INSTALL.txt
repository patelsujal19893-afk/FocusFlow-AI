FOCUSFLOW AI - INSTALLATION AND SET-UP
======================================

You need: Python 3.11 or newer, and (for the AI features) a Google Gemini API key.

1. Open a terminal in the project folder (the folder that contains app_problem.py).

2. Create and activate a virtual environment:
       python -m venv .venv
       Windows:      .venv\Scripts\activate
       macOS/Linux:  source .venv/bin/activate

3. Install the dependencies:
       pip install -r requirements.txt

4. Add your Gemini API key (only needed for the AI Lecture Notes and AI Study Chat pages):
   - Create the folder .streamlit (if it does not exist) and inside it a file called secrets.toml
   - Put these two lines in it, with your own key:
         [gemini]
         api_key = "paste-your-own-key-here"
   - secrets.toml is listed in .gitignore. Never commit it, e-mail it or put it in a ZIP file.

5. Start the app:
       python -m streamlit run app_problem.py
   Your browser opens at http://localhost:8501

6. Create a student account on the first screen. Each account gets its own study database in
   user_data/<account-id>/study_planner.db.

RUNNING THE TESTS
       pip install pytest pytest-cov
       python -m pytest -v --cov
   Expected result: 45 passed. No API key is needed for the tests.

DEPLOYING ON RENDER.COM
   render.yaml already contains the start command:
       streamlit run app_problem.py --server.address 0.0.0.0 --server.port $PORT
   Add the Gemini key as a secret file (.streamlit/secrets.toml) in the Render dashboard, not in the repository.

NOTES
   - This is a coursework prototype, not a production authentication service.
   - Data from the old shared study_planner.db is not copied into new accounts automatically.
   - Scanned PDFs (images without a text layer) cannot be read; the app shows a warning.
