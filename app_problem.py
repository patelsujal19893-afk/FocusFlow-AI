"""FocusFlow AI — personalised study planner and lecture assistant.

The existing SQLite/authentication and AI modules are intentionally reused.
No database schema changes are required by this interface redesign.
"""
from __future__ import annotations

import base64
import html
import os
from datetime import date, datetime, time as clock_time, timedelta
from pathlib import Path

import fitz
import pandas as pd
import streamlit as st

import db as db_module
from ai_engine import (
    generate_focus_message,
    rank_delay_risk_tasks,
    recommend_next_task,
    score_tasks,
)
from auth import authenticate, create_account, get_profile
from app_store import (
    create_conversation,
    create_persistent_session,
    get_persistent_session,
    init_store as init_app_store,
    list_conversations,
    load_chat_messages,
    revoke_persistent_session,
    save_chat_message,
)

try:
    from streamlit_cookies_controller import CookieController
except ImportError:  # The app can still run, but Remember me requires this package.
    CookieController = None
from db import (
    add_task,
    delete_task,
    get_daily_study_consistency,
    get_due_reminders,
    get_recent_subject_hours,
    get_setting,
    get_study_streak,
    get_subject_daily_hours,
    get_subject_performance,
    init_db,
    list_study_logs,
    list_tasks,
    log_study_session,
    mark_task_completed,
    set_setting,
    update_task,
)
from notes_ai import (
    generate_chat_response,
    generate_flashcards,
    generate_quiz,
    generate_summary,
)
from scheduler import generate_timetable, generate_weekly_action_plan

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "user_data"
ASSET_DIR = BASE_DIR / "images"
PENDING_COOKIE_KEY = "ff_pending_cookie"  # survives the _ff_ clean-up on log out
SESSION_COOKIE_NAME = "focusflow_session_v1"
SESSION_DAYS = 30
STARTUP_INTRO_VERSION = "midnight-focus-v2"
STARTUP_INTRO_STATE_KEY = "_ff_startup_intro_version"
STARTUP_INTRO_SECONDS = 5.0  # length of the intro animation, including its fade-out

st.set_page_config(
    page_title="FocusFlow AI",
    page_icon="✨",
    layout="wide",
    initial_sidebar_state="expanded",
)


def load_css(theme: str = "light", motion_mode: str = "balanced") -> None:
    """Load the shared Atelier design system plus the selected theme/motion mode."""
    css_path = BASE_DIR / "style.css"
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    if theme == "dark":
        css += DARK_THEME_CSS + ATELIER_DARK_CSS
    if motion_mode == "reduced":
        css += REDUCED_MOTION_CSS
    marker = '<div class="ff-neo-dark" aria-hidden="true"></div>' if theme == "dark" else ""
    st.markdown(f"<style>{css}</style>{marker}", unsafe_allow_html=True)


DARK_THEME_CSS = r"""
/* Midnight Focus - dark mode: same layout, darker design tokens */
:root {
  --bg:#070b16; --bg-tint:#0b1122;
  --surface:#0f1629; --surface-2:#121a30; --surface-3:#18213a;
  --line:#1f2a44; --line-strong:#2b3858;
  --ink:#eef2ff; --ink-2:#c3cbe3; --muted:#8a95b3; --faint:#5f6a88;
  --brand:#818cf8; --brand-2:#a5b4fc; --brand-soft:rgba(129,140,248,.14); --brand-ink:#c7d2fe;
  --teal:#2dd4bf; --teal-2:#5eead4; --teal-soft:rgba(45,212,191,.12);
  --amber:#fbbf24; --amber-soft:rgba(251,191,36,.12);
  --rose:#fb7185; --rose-soft:rgba(251,113,133,.12);
  --green:#34d399; --green-soft:rgba(52,211,153,.12);
  --grad:linear-gradient(135deg,#6366f1 0%,#818cf8 45%,#14b8a6 100%);
  --grad-soft:linear-gradient(135deg,rgba(129,140,248,.14),rgba(45,212,191,.10));
  --hero:linear-gradient(135deg,#0d1330 0%,#1e1b4b 52%,#0c3b3a 100%);
  --sh-1:0 1px 2px rgba(0,0,0,.3); --sh-2:0 14px 34px -14px rgba(0,0,0,.6); --sh-3:0 24px 60px -20px rgba(0,0,0,.75);
  --ring:0 0 0 4px rgba(129,140,248,.22);
}
[data-testid="stAppViewContainer"]::before {
  background:radial-gradient(32% 30% at 15% 12%,rgba(99,102,241,.22),transparent 70%),
             radial-gradient(28% 26% at 88% 10%,rgba(20,184,166,.14),transparent 70%),
             radial-gradient(30% 28% at 75% 90%,rgba(129,140,248,.10),transparent 70%) !important;
}
[data-testid="stAppViewContainer"]::after { opacity:.7; }
.stApp, .stApp [data-testid="stMarkdownContainer"] { color:var(--ink-2); }
.stApp [data-testid="stMarkdownContainer"] strong { color:var(--ink); }
.stApp [data-testid="stSidebar"] [class*="st-key-ff-theme-"][class*="-active"] .stButton > button { background:var(--brand) !important; border-color:var(--brand) !important; color:#0b1020 !important; }
.stApp [data-baseweb="input"] input, .stApp [data-baseweb="base-input"], .stApp [data-baseweb="base-input"] input,
.stApp [data-baseweb="textarea"] textarea, .stApp [data-testid="stNumberInputContainer"], .stApp [data-testid="stNumberInputContainer"] input,
.stApp [data-testid="stDateInput"] input, .stApp [data-testid="stTimeInput"] input { background:var(--surface) !important; color:var(--ink) !important; }
.stApp [data-testid="stChatInput"], .stApp [data-testid="stChatInput"] > div, .stApp [data-testid="stChatInputTextArea"] { background:var(--surface) !important; color:var(--ink) !important; }
.stApp [data-testid="stBottomBlockContainer"], .stApp [data-testid="stBottom"] > div { background:transparent !important; }
.stApp [data-testid="stExpander"] summary, .stApp [data-testid="stExpander"] details { background:var(--surface) !important; }
.stApp [data-testid="stVegaLiteChart"], .stApp [data-testid="stArrowVegaLiteChart"], .stApp .stVegaLiteChart { filter:invert(.9) hue-rotate(180deg) saturate(1.2); border-radius:12px; }
.stApp [data-testid="stFileUploaderDropzone"] { background:var(--surface) !important; }
.stApp [data-testid="stFileUploaderDropzone"] * { color:var(--ink-2) !important; }
.ff-deadline-date { color:var(--amber) !important; }
.ff-avatar { box-shadow:0 0 0 3px var(--surface), 0 0 0 4px rgba(129,140,248,.5); }
.ff-metric-card:hover, .ff-insight-card:hover, .ff-list-card:hover, .ff-tool-panel:hover { box-shadow:0 0 0 1px rgba(129,140,248,.35), 0 18px 40px -18px rgba(99,102,241,.55) !important; }
[data-baseweb="popover"] ul, [data-baseweb="popover"] [role="listbox"], [data-baseweb="menu"] { background:var(--surface-2) !important; }
[data-baseweb="popover"] li, [data-baseweb="popover"] [role="option"] { color:var(--ink) !important; }
[data-baseweb="popover"] li:hover, [data-baseweb="popover"] [aria-selected="true"] { background:var(--surface-3) !important; }
.stApp [data-testid="stDataFrame"] { filter:invert(.92) hue-rotate(180deg) saturate(.8); }
.stApp [data-testid="stCheckbox"] p, .stApp [data-testid="stRadio"] p { color:var(--ink-2) !important; }
.stApp [data-testid="stTooltipIcon"] svg { color:var(--muted) !important; }
"""

ATELIER_DARK_CSS = ""

REDUCED_MOTION_CSS = r"""
*,*::before,*::after { scroll-behavior:auto !important; animation-duration:.01ms !important; animation-iteration-count:1 !important; transition-duration:.01ms !important; }
.ff-splash { display:none !important; }
"""



def image_as_data_uri(path: Path) -> str | None:
    if not path.exists():
        return None
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    suffix = path.suffix.lower()
    mime = "image/png" if suffix == ".png" else "image/jpeg"
    return f"data:{mime};base64,{encoded}"


def render_robot(size: str = "medium") -> None:
    robot_uri = image_as_data_uri(ASSET_DIR / "ai_companion.png")
    if robot_uri:
        st.markdown(
            f'<div class="ff-robot-wrap ff-robot-{size}"><img src="{robot_uri}" alt="FocusFlow AI companion" /></div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown('<div class="ff-robot-fallback">✦</div>', unsafe_allow_html=True)


def render_startup_intro() -> None:
    """Play the FocusFlow Atelier brand reveal once per Streamlit session."""
    now = datetime.now().timestamp()
    if st.session_state.get(STARTUP_INTRO_STATE_KEY) != STARTUP_INTRO_VERSION:
        st.session_state[STARTUP_INTRO_STATE_KEY] = STARTUP_INTRO_VERSION
        st.session_state["ff_startup_intro_seen"] = True
        st.session_state["_ff_intro_started_at"] = now
    # Streamlit reruns the script a moment after the first load (for example when
    # the login cookie arrives). Keep drawing the same intro until it has finished,
    # otherwise it disappears after a fraction of a second.
    started = st.session_state.get("_ff_intro_started_at")
    if started is None or now - started > STARTUP_INTRO_SECONDS:
        # Keep one (invisible) element in the same place so the widgets below it
        # are not rebuilt - otherwise open tabs and typed text would reset.
        st.markdown('<span class="ff-intro-slot" aria-hidden="true"></span>', unsafe_allow_html=True)
        return
    robot_uri = image_as_data_uri(ASSET_DIR / "ai_companion.png")
    robot_markup = f'<div class="ff-splash-robot"><img src="{robot_uri}" alt="" /></div>' if robot_uri else ""
    word = "FocusFlow"
    letters = "".join(
        f'<span style="animation-delay:{0.9 + i * 0.07:.2f}s">{ch}</span>' for i, ch in enumerate(word)
    )
    intro_markup = (
        '<div class="ff-splash" role="status" aria-label="FocusFlow AI is loading">'
        '<div class="ff-splash-glow"></div><div class="ff-splash-grid"></div>'
        '<div class="ff-splash-rings" aria-hidden="true"><i></i><i></i><i></i><b></b></div>'
        '<div class="ff-splash-center">'
        '<svg class="ff-splash-mark" viewBox="0 0 100 100" aria-hidden="true">'
        '<defs><linearGradient id="ffSplashGrad" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#818cf8"/><stop offset="1" stop-color="#2dd4bf"/></linearGradient></defs>'
        '<circle class="ring" cx="50" cy="50" r="46"/>'
        '<path class="spark" d="M50 18 C54 40 60 46 82 50 C60 54 54 60 50 82 C46 60 40 54 18 50 C40 46 46 40 50 18Z"/>'
        '</svg>'
        f'<div class="ff-splash-word">{letters}<em>AI</em></div>'
        '<div class="ff-splash-tag">PLAN · FOCUS · LEARN</div>'
        '<div class="ff-splash-pills"><span><i></i>SMART PLANNER</span><span><i></i>AI REVISION</span><span><i></i>FOCUS TIMER</span></div>'
        '</div>'
        f'{robot_markup}'
        '<div class="ff-splash-bar"><span></span></div>'
        '</div>'
    )
    st.markdown(intro_markup, unsafe_allow_html=True)


def render_chat_bubble(entry: dict, index: int) -> None:
    """Render a right-aligned student bubble or left-aligned Nova response."""
    role = "user" if entry.get("role") == "user" else "assistant"
    content = str(entry.get("content", ""))
    if role == "user":
        _, message_column = st.columns([1.0, 4.2], gap="small")
        with message_column:
            with st.container(key=f"ff-chat-user-{index}", border=False):
                st.markdown(
                    '<div class="ff-chat-bubble-meta ff-chat-user-meta"><span class="ff-chat-mini-avatar">Y</span><span>YOU</span></div>',
                    unsafe_allow_html=True,
                )
                st.markdown(content)
                if entry.get("created_at"):
                    st.caption(str(entry["created_at"])[11:16])
    else:
        message_column, _ = st.columns([4.2, 1.0], gap="small")
        with message_column:
            with st.container(key=f"ff-chat-nova-{index}", border=False):
                st.markdown(
                    '<div class="ff-chat-bubble-meta"><span class="ff-chat-mini-avatar ff-chat-nova-avatar">✦</span><span>NOVA <i>· AI STUDY COMPANION</i></span></div>',
                    unsafe_allow_html=True,
                )
                st.markdown(content)
                if entry.get("created_at"):
                    st.caption(str(entry["created_at"])[11:16])


def render_typing_indicator() -> None:
    """Display an animated typing indicator while Gemini is generating a reply."""
    typing_markup = (
        '<div class="ff-chat-typing" role="status" aria-label="Nova is typing">'
        '<span class="ff-chat-typing-avatar">✦</span><div><b>Nova is thinking</b>'
        '<div class="ff-typing-dots"><i></i><i></i><i></i></div></div></div>'
    )
    st.markdown(typing_markup, unsafe_allow_html=True)


def render_metric_card(label: str, value: str, note: str = "", icon: str = "✦") -> None:
    safe_label = html.escape(str(label))
    safe_value = html.escape(str(value))
    safe_note = html.escape(str(note))
    st.markdown(
        f"""
        <div class="ff-metric-card">
          <div class="ff-metric-top"><span>{safe_label}</span><span class="ff-metric-icon">{icon}</span></div>
          <div class="ff-metric-value">{safe_value}</div>
          <div class="ff-metric-note">{safe_note or '&nbsp;'}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_header(title: str, subtitle: str = "") -> None:
    """Consistent editorial heading used by every workspace page."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    st.markdown(
        '<div class="ff-atelier-section-head">'
        '<div class="ff-atelier-section-kicker"><span></span> FOCUSFLOW  /  LEARNING SPACE</div>'
        f'<div class="ff-section-title">{safe_title}</div>'
        + (f'<div class="ff-section-subtitle">{safe_subtitle}</div>' if subtitle else '')
        + '</div>',
        unsafe_allow_html=True,
    )


def render_task_table(tasks: list[dict], show_status: bool = True) -> None:
    if not tasks:
        st.info("No tasks to show yet. Add your first task to build your study plan.")
        return
    columns = ["subject", "title", "deadline", "difficulty", "importance", "estimated_hours"]
    if show_status:
        columns.insert(3, "status")
    frame = pd.DataFrame(tasks)
    visible = [column for column in columns if column in frame.columns]
    frame = frame[visible].rename(
        columns={
            "subject": "Subject",
            "title": "Task",
            "deadline": "Deadline",
            "status": "Status",
            "difficulty": "Difficulty",
            "importance": "Importance",
            "estimated_hours": "Planned hours",
        }
    )
    st.dataframe(frame, use_container_width=True, hide_index=True)


def render_public_theme_switch() -> None:
    """Allow a visitor to preview themes and replay the branded intro."""
    current = st.session_state.get("theme_mode", "light")
    st.markdown('<div class="ff-public-theme-label">APPEARANCE</div>', unsafe_allow_html=True)
    light_col, dark_col, preview_col, _ = st.columns([1.0, 1.0, 1.55, 3.1], gap="small")
    with light_col:
        if st.button("Light", key="ff-public-theme-light", icon=":material/light_mode:", use_container_width=True,
                     type="primary" if current == "light" else "secondary"):
            st.session_state["theme_mode"] = "light"
            st.rerun()
    with dark_col:
        if st.button("Dark", key="ff-public-theme-dark", icon=":material/dark_mode:", use_container_width=True,
                     type="primary" if current == "dark" else "secondary"):
            st.session_state["theme_mode"] = "dark"
            st.rerun()
    with preview_col:
        if st.button("Replay intro", key="ff-public-preview-intro", icon=":material/play_circle:", use_container_width=True):
            st.session_state.pop(STARTUP_INTRO_STATE_KEY, None)
            st.rerun()


def show_login(cookie_controller=None) -> None:
    st.markdown('<div class="ff-auth-shell">', unsafe_allow_html=True)
    left, right = st.columns([1.05, 0.95], gap="large")
    with left:
        st.markdown(
            """
            <div class="ff-auth-panel">
              <div class="ff-auth-kicker">YOUR PERSONAL STUDY SPACE</div>
              <h1>Make every<br><span>study session</span><br>count.</h1>
              <p>Plan with clarity, stay focused and turn your lecture notes into a smarter way to learn.</p>
              <div class="ff-auth-points">
                <span>◆ Personalised AI study planning</span>
                <span>◆ Clear progress and weekly insights</span>
                <span>◆ Quizzes, flashcards and summaries from your notes</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_robot("large")
    with right:
        st.markdown('<div class="ff-auth-card">', unsafe_allow_html=True)
        st.markdown('<div class="ff-brand-lockup"><span class="ff-brand-mark">✦</span><div><b>FocusFlow AI</b><small>STUDENT WORKSPACE</small></div></div>', unsafe_allow_html=True)
        login_tab, signup_tab = st.tabs(["Log in", "Create account"])
        with login_tab:
            st.markdown("### Welcome back")
            st.caption("Sign in to continue your learning journey.")
            email = st.text_input("Email address", placeholder="you@university.ac.uk", key="login_email")
            show_password = st.session_state.get("login_show_password", False)
            password = st.text_input(
                "Password",
                type="default" if show_password else "password",
                key="login_password",
            )
            st.checkbox("Show password", key="login_show_password")
            remember_me = st.checkbox("Keep me signed in on this device (30 days)", value=True, key="login_remember_me")
            submit = st.button("Log in to FocusFlow  →", use_container_width=True, key="login_submit")
            if submit:
                if not email.strip() or not password:
                    st.error("Enter your email address and password.")
                else:
                    user = authenticate(email, password)
                    if user:
                        st.session_state["user_id"] = user["id"]
                        st.session_state["user_name"] = user["name"]
                        st.session_state["navigation_page"] = "Dashboard"
                        _persist_login(user["id"], remember_me, cookie_controller)
                        st.rerun()
                    st.error("The email address or password is incorrect.")
            st.caption("Password reset is not configured in the current account module.")
        with signup_tab:
            st.markdown("### Create your student account")
            st.caption("Your study data is stored in a separate local database for your account.")
            name = st.text_input("Full name", placeholder="Your name", key="signup_name")
            signup_email = st.text_input("Email address", placeholder="you@university.ac.uk", key="signup_email")
            signup_show = st.session_state.get("signup_show_password", False)
            signup_password = st.text_input(
                "Create password",
                type="default" if signup_show else "password",
                key="signup_password",
            )
            confirm = st.text_input(
                "Confirm password",
                type="default" if signup_show else "password",
                key="signup_confirm",
            )
            st.checkbox("Show password", key="signup_show_password")
            remember_signup = st.checkbox("Keep me signed in on this device (30 days)", value=True, key="signup_remember_me")
            create = st.button("Create student account  →", use_container_width=True, key="signup_submit")
            if create:
                if not name.strip() or not signup_email.strip() or not signup_password:
                    st.error("Please complete all fields.")
                elif signup_password != confirm:
                    st.error("The passwords do not match.")
                elif len(signup_password) < 8:
                    st.error("Use a password with at least 8 characters.")
                else:
                    try:
                        user = create_account(name, signup_email, signup_password)
                        st.session_state["user_id"] = user["id"]
                        st.session_state["user_name"] = user["name"]
                        st.session_state["navigation_page"] = "Dashboard"
                        _persist_login(user["id"], remember_signup, cookie_controller)
                        st.success("Your account is ready.")
                        st.rerun()
                    except ValueError as error:
                        st.error(str(error))
        st.markdown('</div>', unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)



def _cookie_secure_flag() -> bool:
    """Use Secure on HTTPS; FOCUSFLOW_COOKIE_SECURE can explicitly override it."""
    override = os.getenv("FOCUSFLOW_COOKIE_SECURE")
    if override is not None:
        return override.strip().lower() in {"1", "true", "yes", "on"}
    try:
        if str(st.context.url).lower().startswith("https://"):
            return True
        forwarded = st.context.headers.get("X-Forwarded-Proto", "")
        return "https" in forwarded.lower()
    except Exception:
        return False


def _persist_login(user_id: str, remember: bool, cookie_controller=None) -> None:
    if cookie_controller is None:
        return
    try:
        previous_token = st.context.cookies.get(SESSION_COOKIE_NAME)
    except Exception:
        try:
            previous_token = (cookie_controller.getAll() or {}).get(SESSION_COOKIE_NAME)
        except Exception:
            previous_token = None
    if previous_token:
        revoke_persistent_session(previous_token)
    if not remember:
        st.session_state[PENDING_COOKIE_KEY] = {"op": "remove"}
        return
    token = create_persistent_session(user_id, lifetime_days=SESSION_DAYS)
    # The browser cookie is written on the next normal page run (see
    # _apply_pending_cookie). Writing it here, just before st.rerun(), meant the
    # browser sometimes never received it.
    st.session_state[PENDING_COOKIE_KEY] = {"op": "set", "token": token}
    st.session_state["_ff_session_token"] = token


def _apply_pending_cookie(cookie_controller=None) -> None:
    """Carry out a queued cookie write/remove on a run that is not interrupted by st.rerun()."""
    pending = st.session_state.pop(PENDING_COOKIE_KEY, None)
    if not pending or cookie_controller is None:
        return
    try:
        if pending.get("op") == "set":
            # The component supports Secure and SameSite but not HttpOnly. The cookie
            # contains only a random opaque verifier; the server validates/revokes it.
            cookie_controller.set(
                SESSION_COOKIE_NAME,
                pending["token"],
                path="/",
                expires=datetime.now() + timedelta(days=SESSION_DAYS),
                max_age=SESSION_DAYS * 24 * 60 * 60,
                secure=_cookie_secure_flag(),
                same_site="strict",
            )
        else:
            cookie_controller.remove(SESSION_COOKIE_NAME)
    except Exception:
        if pending.get("op") == "set":
            # Component not ready: keep the log-in for this visit, drop the unused token.
            revoke_persistent_session(pending.get("token"))


def _restore_login(cookie_controller=None) -> bool:
    if st.session_state.get("user_id"):
        return True
    if cookie_controller is None:
        return False
    try:
        try:
            cookies = st.context.cookies
            token = cookies.get(SESSION_COOKIE_NAME)
        except Exception:
            cookies = cookie_controller.getAll() or {}
            token = cookies.get(SESSION_COOKIE_NAME)
        user_id = get_persistent_session(token)
        if user_id:
            profile = get_profile(user_id)
            if profile:
                st.session_state["user_id"] = user_id
                st.session_state["user_name"] = profile.get("name", "Student")
                st.session_state["_ff_session_token"] = token
                return True
        if token:
            cookie_controller.remove(SESSION_COOKIE_NAME)
    except Exception:
        # A cookie component can be unavailable on first browser handshake;
        # the regular sign-in route remains available in that case.
        return False
    return False


def _load_or_create_chat(user_id: str) -> None:
    if st.session_state.get("_ff_chat_user") == user_id and st.session_state.get("chat_conversation_id"):
        return
    conversations = list_conversations(user_id, limit=20)
    if conversations:
        conversation_id = conversations[0]["id"]
    else:
        conversation_id = create_conversation(user_id)
    st.session_state["_ff_chat_user"] = user_id
    st.session_state["chat_conversation_id"] = conversation_id
    st.session_state["chat_history"] = load_chat_messages(user_id, conversation_id)


def get_week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def add_suggested_times(plan: list[dict], start_time: str) -> list[dict]:
    """Add clearly-labelled suggested clock times; these are not saved calendar events."""
    try:
        first_time = clock_time.fromisoformat(start_time)
    except ValueError:
        first_time = clock_time(9, 0)
    cursors: dict[str, datetime] = {}
    timed_plan: list[dict] = []
    for source in plan:
        row = dict(source)
        day_key = row["date"]
        if day_key not in cursors:
            cursors[day_key] = datetime.combine(date.fromisoformat(day_key), first_time)
        start = cursors[day_key]
        end = start + timedelta(hours=float(row.get("hours", 0)))
        row["start_time"] = start.strftime("%H:%M")
        row["end_time"] = end.strftime("%H:%M")
        cursors[day_key] = end + timedelta(minutes=10)
        timed_plan.append(row)
    return timed_plan


def build_deadline_map(tasks: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for task in tasks:
        grouped.setdefault(task["deadline"], []).append(task)
    return grouped


def render_atelier_topbar(profile: dict | None, page: str = "Dashboard") -> None:
    """Slim app bar: where you are on the left, who you are and today's date on the right."""
    name = (profile or {}).get("name") or st.session_state.get("user_name", "Student")
    safe_name = html.escape(str(name).split()[0])
    today_label = date.today().strftime("%a %d %b %Y")
    st.markdown(
        '<div class="ff-atelier-topbar">'
        '<div class="ff-atelier-topbar-brand"><span class="ff-atelier-mini-mark">✦</span>'
        f'<span><strong>{html.escape(page)}</strong><small>FocusFlow AI · Student workspace</small></span></div>'
        f'<div class="ff-atelier-topbar-right"><span class="ff-atelier-greeting"><i></i> Signed in as {safe_name}</span>'
        f'<span class="ff-atelier-topbar-date">{today_label}</span></div>'
        '</div>',
        unsafe_allow_html=True,
    )


def render_dashboard(
    profile: dict | None,
    pending: list[dict],
    completed: list[dict],
    all_tasks: list[dict],
    scored: list[dict],
    logs: list[dict],
    consistency: list[dict],
    streak: int,
    recommendation: dict | None,
    recommendation_message: str,
    coach_message: str,
    deadlines: list[dict],
    daily_hours: float,
    day_start_time: str,
    weekly_goal: float,
) -> None:
    name = (profile or {}).get("name") or st.session_state.get("user_name", "Student")
    hour = datetime.now().hour
    greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    total_hours = sum(float(row.get("hours", 0)) for row in logs)
    seven_day_hours = sum(float(row.get("total_hours", 0)) for row in consistency[-7:])
    rate = (len(completed) / len(all_tasks) * 100) if all_tasks else 0

    st.markdown(
        f"""
        <div class="ff-page-heading">
          <div><div class="ff-eyebrow">YOUR LEARNING OVERVIEW</div>
          <h1>{html.escape(greeting)}, {html.escape(name.split()[0])} <span class="ff-spark">✦</span></h1>
          <p>Here’s your study pulse for today. Small steps make strong progress.</p></div>
          <div class="ff-date-pill">{date.today().strftime('%A, %d %B %Y')}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    robot_uri = image_as_data_uri(ASSET_DIR / "ai_companion.png")
    robot_markup = f'<img src="{robot_uri}" alt="FocusFlow AI companion" />' if robot_uri else "✦"
    st.markdown(
        f"""
        <div class="ff-dashboard-hero">
          <div><div class="ff-hero-badge">✦ YOUR AI STUDY COMPANION</div>
          <h2>Your goals,<br><span>within reach.</span></h2>
          <p>Stay on top of your priorities with a study plan shaped around your workload and progress.</p>
          <div class="ff-hero-tags"><span>SMART PLANNING</span><span>FOCUSED LEARNING</span><span>REAL PROGRESS</span></div></div>
          <div class="ff-dashboard-robot">{robot_markup}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    metric_cols = st.columns(4)
    with metric_cols[0]:
        render_metric_card("Total study time", f"{total_hours:.1f}h", "All recorded sessions", "◷")
    with metric_cols[1]:
        render_metric_card("Study streak", f"{streak} days", "Consecutive study days", "✧")
    with metric_cols[2]:
        render_metric_card("Tasks completed", f"{len(completed)} / {len(all_tasks)}", f"{rate:.0f}% completion rate", "✓")
    with metric_cols[3]:
        render_metric_card("This week", f"{seven_day_hours:.1f}h", f"Weekly goal: {weekly_goal:g}h", "◴")

    goal_percent = min(100.0, (seven_day_hours / weekly_goal * 100.0)) if weekly_goal > 0 else 0.0
    goal_degrees = round(goal_percent * 3.6, 1)
    goal_message = "You have reached your weekly target." if goal_percent >= 100 else "A little progress each day adds up."
    st.markdown(
        f'<div class="ff-weekly-goal-panel"><div class="ff-weekly-goal-ring" style="--goal-progress:{goal_degrees}deg"><span>{goal_percent:.0f}%</span></div>'
        f'<div class="ff-weekly-goal-copy"><small>YOUR WEEKLY FOCUS GOAL</small><b>{seven_day_hours:.1f}h <i>of</i> {weekly_goal:g}h</b>'
        f'<p>{html.escape(goal_message)}</p></div><div class="ff-weekly-goal-meta"><span>KEEP YOUR MOMENTUM</span><b>{max(0.0, weekly_goal - seven_day_hours):.1f}h to go</b></div></div>',
        unsafe_allow_html=True,
    )

    main_col, side_col = st.columns([1.45, 1], gap="large")
    with main_col:
        section_header("Weekly study activity", "Your recorded study hours over the last seven days.")
        activity = pd.DataFrame(consistency)
        if not activity.empty:
            activity = activity.tail(7).copy()
            activity["day"] = pd.to_datetime(activity["study_date"]).dt.strftime("%a")
            st.bar_chart(activity.set_index("day")[["total_hours"]], use_container_width=True, color="#6366f1")
        else:
            st.info("Your study activity will appear here after you log a session.")
        section_header("Upcoming study plan", "Suggested blocks generated from your pending tasks.")
        today_plan = add_suggested_times(generate_timetable(scored, daily_hours=daily_hours, days=7), day_start_time)
        today_blocks = [row for row in today_plan if row["date"] == date.today().isoformat()]
        if today_blocks:
            for block in today_blocks[:4]:
                st.markdown(
                    f'<div class="ff-list-card"><div><b>{html.escape(block["task"])}</b><small>{html.escape(block["subject"])} · {block["start_time"]}–{block["end_time"]}</small></div><span>{block["hours"]:g}h</span></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.caption("No generated study blocks for today. Add a task or update your available study time.")
    with side_col:
        section_header("AI study insight", "A recommendation based on your task and study history.")
        st.markdown(
            f'<div class="ff-insight-card"><div class="ff-insight-icon">✦</div><b>{html.escape(coach_message)}</b><p>{html.escape(recommendation_message if recommendation else "Add a task to receive a personalised recommendation.")}</p></div>',
            unsafe_allow_html=True,
        )
        section_header("Upcoming deadlines", "Your next due dates.")
        if deadlines:
            for task in deadlines[:5]:
                due_day = date.fromisoformat(task["deadline"])
                label = "Overdue" if due_day < date.today() else "Today" if due_day == date.today() else due_day.strftime("%d %b")
                st.markdown(
                    f'<div class="ff-deadline-row"><span class="ff-deadline-date">{html.escape(label)}</span><div><b>{html.escape(task["title"])}</b><small>{html.escape(task["subject"])}</small></div></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.success("No pending deadlines. You’re all caught up!")


def render_study_plan(pending: list[dict], all_tasks: list[dict], scored: list[dict], daily_hours: float, day_start_time: str) -> None:
    section_header("My Study Plan", "Capture your assignments, set priorities and turn them into a realistic plan.")
    with st.container(border=True, key="ff-card-1"):
        st.markdown("#### Add a new study task")
        with st.form("add_task_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                subject = st.text_input("Subject", placeholder="Advanced Software Engineering")
            with c2:
                title = st.text_input("Task title", placeholder="Revise software architecture")
            c3, c4, c5 = st.columns(3)
            with c3:
                due = st.date_input("Deadline", min_value=date.today(), value=date.today() + timedelta(days=7))
            with c4:
                difficulty = st.slider("Difficulty", 1, 10, 5)
            with c5:
                importance = st.slider("Importance", 1, 10, 5)
            estimated = st.number_input("Estimated study hours", 0.5, 200.0, 2.0, 0.5)
            create_task = st.form_submit_button("＋ Add task", use_container_width=True)
        if create_task:
            if not subject.strip() or not title.strip():
                st.error("Please provide both a subject and a task title.")
            else:
                add_task(subject, title, due, difficulty, importance, estimated)
                st.success("Task added to your study plan.")
                st.rerun()

    st.markdown("### Your tasks")
    pending_col, completed_col = st.columns([1.35, 1])
    with pending_col:
        st.markdown("#### In progress")
        pending_sorted = sorted(pending, key=lambda row: (row["deadline"], row["title"]))
        render_task_table(pending_sorted)
        if pending_sorted:
            options = {f"{task['subject']} · {task['title']} · due {task['deadline']}": task["id"] for task in pending_sorted}
            selection = st.selectbox("Select a task to complete", list(options), key="complete_task_select")
            if st.button("Mark selected task complete", use_container_width=True):
                mark_task_completed(options[selection])
                st.session_state["_ff_achievement"] = "Task completed — you're building great momentum!"
                st.rerun()
    with completed_col:
        st.markdown("#### Completed")
        render_task_table(all_tasks and [task for task in all_tasks if task["status"] == "completed"] or [])

    if pending:
        with st.expander("Edit or delete a task", icon=":material/edit:"):
            edit_options = {f"{task['subject']} · {task['title']} · due {task['deadline']}": task for task in sorted(pending, key=lambda row: row["deadline"])}
            chosen_label = st.selectbox("Task to change", list(edit_options), key="edit_task_select")
            chosen = edit_options[chosen_label]
            with st.form(f"edit_task_form_{chosen['id']}"):
                e1, e2 = st.columns(2)
                with e1:
                    new_subject = st.text_input("Subject", value=chosen["subject"])
                with e2:
                    new_title = st.text_input("Task title", value=chosen["title"])
                e3, e4, e5 = st.columns(3)
                with e3:
                    new_due = st.date_input("Deadline", value=date.fromisoformat(chosen["deadline"]))
                with e4:
                    new_difficulty = st.slider("Difficulty", 1, 10, int(chosen["difficulty"]))
                with e5:
                    new_importance = st.slider("Importance", 1, 10, int(chosen["importance"]))
                new_hours = st.number_input("Estimated study hours", 0.5, 200.0, float(chosen["estimated_hours"]), 0.5)
                save_col, delete_col = st.columns([2, 1])
                with save_col:
                    save_edit = st.form_submit_button("Save changes", use_container_width=True)
                with delete_col:
                    confirm_delete = st.checkbox("Confirm delete")
                    delete_clicked = st.form_submit_button("Delete task", use_container_width=True)
            if save_edit:
                if not new_subject.strip() or not new_title.strip():
                    st.error("Please provide both a subject and a task title.")
                else:
                    update_task(chosen["id"], new_subject, new_title, new_due, new_difficulty, new_importance, new_hours)
                    st.success("Task updated.")
                    st.rerun()
            if delete_clicked:
                if not confirm_delete:
                    st.warning("Tick 'Confirm delete' first. Study time already logged for this task is kept.")
                else:
                    delete_task(chosen["id"])
                    st.success("Task deleted.")
                    st.rerun()

    st.divider()
    section_header("AI-generated timetable", "A suggested allocation based on deadlines, task priorities and your daily availability.")
    days = st.slider("Planning window", 1, 30, 7, key="study_plan_days")
    schedule = add_suggested_times(generate_timetable(scored, daily_hours=daily_hours, days=days), day_start_time)
    if schedule:
        schedule_df = pd.DataFrame(schedule).rename(
            columns={"date": "Date", "start_time": "Suggested start", "end_time": "Suggested end", "subject": "Subject", "task": "Study task", "hours": "Planned hours"}
        )
        st.dataframe(schedule_df, use_container_width=True, hide_index=True)
        st.download_button(
            "Download study plan CSV",
            schedule_df.to_csv(index=False),
            file_name="focusflow_study_plan.csv",
            mime="text/csv",
        )
    else:
        st.info("Add a pending task with remaining hours to generate your timetable.")


def render_calendar(pending: list[dict], completed: list[dict], scored: list[dict], daily_hours: float, day_start_time: str) -> None:
    section_header("Calendar & timetable", "Review assignment deadlines and your generated weekly study schedule.")
    deadlines = build_deadline_map(pending + completed)
    today = date.today()
    first = today.replace(day=1)
    month_grid_start = get_week_start(first)
    # Calendar month grid: dates are based on the actual current month and actual task deadlines.
    cols = st.columns(7)
    for col, day_name in zip(cols, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
        with col:
            st.markdown(f'<div class="ff-calendar-weekday">{day_name}</div>', unsafe_allow_html=True)
    for week in range(6):
        day_cols = st.columns(7)
        for weekday, col in enumerate(day_cols):
            current = month_grid_start + timedelta(days=week * 7 + weekday)
            with col:
                is_current_month = current.month == today.month
                day_tasks = deadlines.get(current.isoformat(), [])
                classes = "ff-calendar-day"
                if current == today:
                    classes += " is-today"
                if not is_current_month:
                    classes += " is-outside"
                task_labels = "".join(
                    f'<div class="ff-calendar-event">{html.escape(task["title"][:20])}</div>'
                    for task in day_tasks[:2]
                )
                st.markdown(
                    f'<div class="{classes}"><span>{current.day}</span>{task_labels}</div>',
                    unsafe_allow_html=True,
                )

    st.caption("Calendar markers show task deadlines recorded in your database. Other lecture or personal events are not currently stored by this project.")
    st.divider()
    section_header("This week’s suggested timetable", "Suggested study sessions, using your selected daily start time. They are generated blocks, not saved class events.")
    plan = add_suggested_times(generate_timetable(scored, daily_hours=daily_hours, days=7), day_start_time)
    if plan:
        by_date: dict[str, list[dict]] = {}
        for item in plan:
            by_date.setdefault(item["date"], []).append(item)
        day_cols = st.columns(7)
        for offset, col in enumerate(day_cols):
            target = today + timedelta(days=offset)
            with col:
                st.markdown(f'<div class="ff-calendar-day-heading">{target.strftime("%a")}<b>{target.day:02d}</b></div>', unsafe_allow_html=True)
                for block in by_date.get(target.isoformat(), []):
                    st.markdown(
                        f'<div class="ff-study-block"><b>{html.escape(block["task"])}</b><span>{html.escape(block["subject"])}</span><small>{block["start_time"]}–{block["end_time"]}</small><small>{block["hours"]:g} h planned</small></div>',
                        unsafe_allow_html=True,
                    )
                if not by_date.get(target.isoformat()):
                    st.caption("No plan")
    else:
        st.info("No study blocks have been generated. Add tasks to populate the timetable.")
    st.markdown("### Upcoming deadlines")
    ordered = sorted(pending, key=lambda row: row["deadline"])
    if ordered:
        for task in ordered[:8]:
            due = date.fromisoformat(task["deadline"])
            with st.container(border=True, key=f"ff-card-deadline-{task['id']}"):
                st.write(f"**{task['title']}** · {task['subject']}")
                st.caption(f"Due {due.strftime('%A, %d %B')} · {task['estimated_hours']:g} estimated hours")
    else:
        st.success("No pending deadlines at the moment.")


def render_focus_sessions(
    pending: list[dict],
    all_tasks: list[dict],
    recommendation: dict | None,
    recommendation_message: str,
    logs: list[dict],
) -> None:
    section_header("Focus sessions", "Protect a block of time, work on one priority and record the time you spend.")
    if recommendation:
        st.markdown(
            f'<div class="ff-insight-card"><div class="ff-insight-icon">✦</div><b>Recommended next task: {html.escape(recommendation["title"])}</b><p>{html.escape(recommendation_message)}</p></div>',
            unsafe_allow_html=True,
        )
    else:
        st.info("Add a task to receive an AI focus recommendation.")

    if "focus_started_at" not in st.session_state:
        st.session_state["focus_started_at"] = None
    if "focus_task_id" not in st.session_state:
        st.session_state["focus_task_id"] = None
    if "focus_subject" not in st.session_state:
        st.session_state["focus_subject"] = ""

    left, right = st.columns([1.1, 0.9], gap="large")
    with left:
        with st.container(border=True, key="ff-card-3"):
            st.markdown("#### Start a focus block")
            task_options = {"Independent study": None}
            task_options.update({f"{task['subject']} · {task['title']}": task["id"] for task in pending})
            selected_task = st.selectbox("What are you working on?", list(task_options), key="focus_task_choice")
            custom_subject = st.text_input("Subject (optional for a linked task)", key="focus_subject_input")
            target_minutes = st.select_slider("Focus target", options=[15, 25, 30, 45, 50, 60, 90], value=25, format_func=lambda value: f"{value} min")
            running = st.session_state.get("focus_started_at") is not None
            if not running and st.button("Start focus session", use_container_width=True):
                linked_task_id = task_options[selected_task]
                linked_task = next((item for item in all_tasks if item["id"] == linked_task_id), None)
                subject = custom_subject.strip() or (linked_task["subject"] if linked_task else "Independent study")
                st.session_state["focus_started_at"] = datetime.now().isoformat(timespec="seconds")
                st.session_state["focus_task_id"] = linked_task_id
                st.session_state["focus_subject"] = subject
                st.session_state["focus_target_minutes"] = target_minutes
                st.rerun()
            elif running:
                started = datetime.fromisoformat(st.session_state["focus_started_at"])
                elapsed = max(0, int((datetime.now() - started).total_seconds()))
                remaining = max(0, int(st.session_state.get("focus_target_minutes", 25) * 60) - elapsed)
                mins, secs = divmod(remaining, 60)
                st.markdown(f'<div class="ff-timer-display">{mins:02d}:{secs:02d}</div>', unsafe_allow_html=True)
                st.caption(f"Started at {started.strftime('%H:%M:%S')} · {st.session_state['focus_subject']}")
                st.info("The timer updates when Streamlit reruns. Use the refresh button below to refresh the elapsed display.")
                refresh_col, finish_col = st.columns(2)
                with refresh_col:
                    if st.button("Refresh timer", use_container_width=True):
                        st.rerun()
                with finish_col:
                    if st.button("End & save session", use_container_width=True):
                        elapsed_hours = max(1 / 60, (datetime.now() - started).total_seconds() / 3600)
                        log_study_session(
                            st.session_state.get("focus_task_id"),
                            st.session_state.get("focus_subject") or "Independent study",
                            date.today(),
                            round(elapsed_hours, 2),
                        )
                        st.session_state["focus_started_at"] = None
                        st.session_state["focus_task_id"] = None
                        st.session_state["focus_subject"] = ""
                        st.session_state["_ff_achievement"] = f"Focus session saved — {elapsed_hours * 60:.0f} minutes of progress!"
                        st.rerun()
    with right:
        with st.container(border=True, key="ff-card-4"):
            st.markdown("#### Your focus rhythm")
            today_hours = sum(
                float(row["hours"]) for row in logs if row.get("study_date") == date.today().isoformat()
            )
            st.metric("Study time logged today", f"{today_hours:.2f} h")
            st.metric("Sessions recorded", len(logs))
            st.caption("Finish your block with ‘End & save session’ to record it in your study history.")

    st.divider()
    st.markdown("### Recent study logs")
    if logs:
        st.dataframe(pd.DataFrame(logs).head(10), use_container_width=True, hide_index=True)
    else:
        st.info("Your completed focus sessions will appear here.")


def render_analytics(
    all_tasks: list[dict],
    pending: list[dict],
    completed: list[dict],
    scored: list[dict],
    logs: list[dict],
    consistency: list[dict],
    subject_stats: list[dict],
    subject_daily: list[dict],
    recent_subject_hours: list[dict],
    risky_tasks: list[dict],
    coach_message: str,
    weak_subject: str,
    daily_hours: float,
) -> None:
    section_header("Progress analytics", "Understand your study consistency, task completion and workload at a glance.")
    total_hours = sum(float(row.get("hours", 0)) for row in logs)
    last_week = sum(float(row.get("total_hours", 0)) for row in consistency[-7:])
    active_days = sum(int(row.get("active_day", 0)) for row in consistency[-7:])
    metrics = st.columns(4)
    with metrics[0]:
        render_metric_card("Total logged hours", f"{total_hours:.1f}h", "Across all study logs", "◷")
    with metrics[1]:
        render_metric_card("Last 7 days", f"{last_week:.1f}h", "Recorded study time", "↗")
    with metrics[2]:
        render_metric_card("Active days", f"{active_days}/7", "Days with study logged", "▦")
    with metrics[3]:
        rate = (len(completed) / len(all_tasks) * 100) if all_tasks else 0
        render_metric_card("Task completion", f"{rate:.0f}%", f"{len(completed)} completed", "✓")

    chart_col, subject_col = st.columns(2, gap="large")
    with chart_col:
        section_header("Daily study consistency", "Last 28 days.")
        consistency_df = pd.DataFrame(consistency)
        if not consistency_df.empty:
            chart_df = consistency_df.copy()
            chart_df["study_date"] = pd.to_datetime(chart_df["study_date"])
            st.line_chart(chart_df.set_index("study_date")[["total_hours"]], use_container_width=True, color="#0d9488")
        else:
            st.info("No study log history yet.")
    with subject_col:
        section_header("Study time by subject", "Last seven days.")
        if recent_subject_hours:
            hours_df = pd.DataFrame(recent_subject_hours).rename(columns={"total_hours": "hours"})
            st.bar_chart(hours_df.set_index("subject")[["hours"]], use_container_width=True, color="#6366f1")
        else:
            st.info("Log sessions against subjects to compare study time.")

    section_header("AI study coach", "A short insight based on your current workload.")
    st.markdown(f'<div class="ff-insight-card"><div class="ff-insight-icon">✦</div><b>{html.escape(coach_message)}</b><p>Current focus subject: {html.escape(weak_subject)}</p></div>', unsafe_allow_html=True)

    left, right = st.columns(2, gap="large")
    with left:
        section_header("Predicted delay risk", "Risk scores are estimates based on current task signals.")
        if risky_tasks:
            risk_frame = pd.DataFrame(risky_tasks)[["subject", "title", "deadline", "days_left", "completion_probability", "delay_risk_score"]].copy()
            risk_frame["completion_probability"] = (risk_frame["completion_probability"] * 100).round(0).astype(str) + "%"
            st.dataframe(risk_frame, use_container_width=True, hide_index=True)
        else:
            st.info("No pending tasks to assess.")
    with right:
        section_header("Subject performance", "Completion rates for each subject.")
        if subject_stats:
            performance = pd.DataFrame(subject_stats).copy()
            performance["completion_rate"] = (performance["completion_rate"] * 100).round(0).astype(str) + "%"
            st.dataframe(performance, use_container_width=True, hide_index=True)
        else:
            st.info("Add tasks in different subjects to see the comparison.")

    section_header("Weekly action plan", "Generate a suggested study allocation for the coming days.")
    p1, p2, p3 = st.columns(3)
    with p1:
        plan_days = st.slider("Days to plan", 3, 14, 7, key="analytics_plan_days")
    with p2:
        plan_hours = st.number_input("Available hours per day", 0.5, 16.0, float(daily_hours), 0.5, key="analytics_plan_hours")
    with p3:
        st.markdown("<div class='ff-plan-button-space'></div>", unsafe_allow_html=True)
        generate = st.button("Generate action plan", use_container_width=True)
    if generate:
        st.session_state["weekly_plan_rows"] = generate_weekly_action_plan(
            scored_tasks=scored,
            daily_hours=float(plan_hours),
            weak_subject=weak_subject,
            days=int(plan_days),
        )
    plan_rows = st.session_state.get("weekly_plan_rows", [])
    if plan_rows:
        plan_df = pd.DataFrame(plan_rows)
        st.dataframe(plan_df, use_container_width=True, hide_index=True)
        st.download_button("Download weekly plan CSV", plan_df.to_csv(index=False), "focusflow_weekly_plan.csv", "text/csv")
    else:
        st.caption("Generate an action plan to see the proposed blocks here.")

    if subject_daily:
        section_header("Subject activity overview", "Recorded hours by subject and date.")
        daily_frame = pd.DataFrame(subject_daily)
        pivot = daily_frame.pivot_table(index="subject", columns="study_date", values="total_hours", aggfunc="sum", fill_value=0)
        st.dataframe(pivot, use_container_width=True)

    if logs:
        section_header("Study session history", "Export your recorded study sessions.")
        log_frame = pd.DataFrame(logs)
        st.dataframe(log_frame, use_container_width=True, hide_index=True)
        st.download_button("Export study sessions CSV", log_frame.to_csv(index=False), "focusflow_study_sessions.csv", "text/csv")



def validate_quiz_questions(raw_questions: object) -> list[dict[str, str | dict[str, str]]]:
    """Validate Gemini quiz JSON before it reaches the UI."""
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("Nova did not return any usable questions. Please generate the quiz again.")
    validated: list[dict[str, str | dict[str, str]]] = []
    for index, item in enumerate(raw_questions, start=1):
        if not isinstance(item, dict):
            continue
        question_text = str(item.get("question", "")).strip()
        options_raw = item.get("options", {})
        if not isinstance(options_raw, dict):
            continue
        options = {letter: str(options_raw.get(letter, "")).strip() for letter in ("A", "B", "C", "D")}
        answer = str(item.get("correct_answer", "")).strip().upper()
        if not question_text or not all(options.values()) or answer not in options:
            continue
        validated.append({
            "question": question_text,
            "options": options,
            "correct_answer": answer,
            "explanation": str(item.get("explanation", "")).strip(),
        })
    if not validated:
        raise ValueError("The quiz response was incomplete or malformed. Please try generating it again.")
    return validated


def score_quiz(questions: list[dict], answers: dict) -> int:
    """Return the number of correctly answered quiz questions."""
    return sum(answers.get(index) == question.get("correct_answer") for index, question in enumerate(questions))


def validate_flashcards(raw_cards: object) -> list[dict[str, str]]:
    """Validate Gemini flashcards before displaying them."""
    if isinstance(raw_cards, dict):
        raw_cards = raw_cards.get("flashcards", [])
    if not isinstance(raw_cards, list):
        raise ValueError("Nova returned an unexpected flashcard format. Please generate the cards again.")

    validated: list[dict[str, str]] = []
    for item in raw_cards:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        answer = str(item.get("answer", "")).strip()
        if question and answer:
            validated.append({"question": question, "answer": answer})
    if not validated:
        raise ValueError("Nova did not return any complete flashcards. Please try again.")
    return validated


def render_lecture_notes() -> None:
    section_header("AI Lecture Notes", "Turn your lecture material into clear summaries, active-recall quizzes and revision cards.")
    st.markdown(
        '<div class="ff-notes-intro"><span class="ff-notes-intro-icon">✦</span>'
        '<div><b>Your personal revision studio</b><p>Upload a PDF once, then choose a tool below. Nova will keep its answers grounded in the text it can extract.</p></div></div>',
        unsafe_allow_html=True,
    )
    st.caption(
        ":material/shield: Privacy: the text of your PDF stays in your session, but when you use Summary, Quiz, "
        "Flashcards or the AI Study Chat it is sent to Google's Gemini API to generate the answer. "
        "On Google's free tier, submitted content may be used by Google to improve its services. "
        "Do not upload documents containing personal or confidential information."
    )
    uploaded = st.file_uploader("Upload lecture notes (PDF)", type=["pdf"], key="lecture_pdf_upload")
    if uploaded is not None:
        try:
            with fitz.open(stream=uploaded.getvalue(), filetype="pdf") as pdf:
                extracted = "\n".join(page.get_text("text") for page in pdf)
            if not extracted.strip():
                st.warning("No selectable text was found. This may be a scanned PDF; OCR is not included in this project.")
            else:
                st.session_state["lecture_context"] = extracted
                st.session_state["lecture_filename"] = uploaded.name
                st.success(f"Text extracted from {uploaded.name}. Nova can now use these notes in your study chat.")
        except Exception as error:
            st.error(f"Could not read this PDF: {error}")

    lecture_text = st.session_state.get("lecture_context", "")
    if not lecture_text:
        st.markdown(
            '<div class="ff-empty-state"><div>▤</div><b>Your lecture workspace is ready</b>'
            '<p>Upload a text-based PDF to create a summary, test your knowledge and build flashcards. Your uploaded text can also provide context for AI Study Chat.</p></div>',
            unsafe_allow_html=True,
        )
        return

    st.markdown(
        f'<div class="ff-upload-chip">▤ &nbsp;{html.escape(st.session_state.get("lecture_filename", "Uploaded lecture notes"))}'
        f' &nbsp;·&nbsp; {len(lecture_text.split()):,} words extracted</div>',
        unsafe_allow_html=True,
    )
    utility_col, preview_col = st.columns([1, 1], gap="small")
    with preview_col:
        with st.expander("Preview extracted text"):
            st.text_area("Lecture text", lecture_text, height=180, disabled=True, label_visibility="collapsed")
    with utility_col:
        if st.button("Remove uploaded notes", key="remove_lecture_notes", use_container_width=True):
            for key in ("lecture_context", "lecture_filename", "lecture_summary", "lecture_quiz", "lecture_flashcards", "quiz_submitted", "quiz_answers"):
                st.session_state.pop(key, None)
            st.rerun()

    st.markdown('<div class="ff-notes-tool-heading"><span>CHOOSE YOUR REVISION TOOL</span><small>Three ways to learn actively</small></div>', unsafe_allow_html=True)
    summary_tab, quiz_tab, flashcard_tab = st.tabs(["✦  SUMMARY", "✧  PRACTICE QUIZ", "▣  FLASHCARDS"])

    with summary_tab:
        st.markdown('<div class="ff-tool-panel"><div class="ff-tool-kicker">01 · UNDERSTAND</div><h3>Lecture summary</h3><p>Get the key ideas, definitions and revision guidance from your uploaded notes.</p></div>', unsafe_allow_html=True)
        if st.button("Generate lecture summary  →", key="generate_lecture_summary", use_container_width=True):
            with st.spinner("Nova is reading your lecture notes…"):
                try:
                    st.session_state["lecture_summary"] = generate_summary(lecture_text)
                    st.session_state.pop("lecture_summary_error", None)
                except Exception as error:
                    st.session_state["lecture_summary_error"] = str(error)
        if st.session_state.get("lecture_summary_error"):
            st.error(f"Summary generation failed: {st.session_state['lecture_summary_error']}")
        if st.session_state.get("lecture_summary"):
            st.markdown('<div class="ff-generated-content">', unsafe_allow_html=True)
            st.markdown(st.session_state["lecture_summary"])
            st.markdown('</div>', unsafe_allow_html=True)

    with quiz_tab:
        st.session_state.setdefault("quiz_round", 0)
        quiz_round = int(st.session_state.get("quiz_round", 0))
        st.markdown('<div class="ff-tool-panel"><div class="ff-tool-kicker">02 · TEST YOURSELF</div><h3>Knowledge check</h3><p>Answer questions based on the actual content of your lecture notes. Review every explanation after submitting.</p></div>', unsafe_allow_html=True)
        count = st.select_slider("Number of questions", options=[3, 5, 10], value=5, key="notes_quiz_count")
        if st.button("Create practice quiz  →", key="create_practice_quiz", use_container_width=True):
            with st.spinner("Nova is preparing your questions…"):
                try:
                    generated = generate_quiz(lecture_text, count)
                    st.session_state["lecture_quiz"] = validate_quiz_questions(generated)
                    st.session_state["quiz_round"] = int(st.session_state.get("quiz_round", 0)) + 1
                    st.session_state.pop("quiz_submitted", None)
                    st.session_state.pop("quiz_answers", None)
                    st.session_state.pop("quiz_generation_error", None)
                except Exception as error:
                    st.session_state["quiz_generation_error"] = str(error)
        if st.session_state.get("quiz_generation_error"):
            st.error(f"Quiz generation failed: {st.session_state['quiz_generation_error']}")
        questions = st.session_state.get("lecture_quiz", [])
        if questions:
            st.markdown(f'<div class="ff-quiz-progress-label">{len(questions)} QUESTIONS <span>·</span> ONE ANSWER EACH</div>', unsafe_allow_html=True)
            with st.form("notes_quiz_form", clear_on_submit=False):
                answers = {}
                for index, question in enumerate(questions):
                    options = question["options"]
                    with st.container(border=True, key=f"ff-card-quiz-{index}"):
                        st.markdown(f'<div class="ff-question-number">QUESTION {index + 1:02d} OF {len(questions):02d}</div>', unsafe_allow_html=True)
                        st.markdown(f'**{html.escape(str(question["question"]))}**')
                        answers[index] = st.radio(
                            "Choose one answer",
                            list(options),
                            format_func=lambda key, values=options: f"{key}. {values[key]}",
                            key=f"notes_quiz_answer_{quiz_round}_{index}",
                            label_visibility="collapsed",
                        )
                quiz_submit = st.form_submit_button("Submit answers and see results  →", use_container_width=True)
            if quiz_submit:
                st.session_state["quiz_answers"] = answers
                st.session_state["quiz_submitted"] = True
            if st.session_state.get("quiz_submitted"):
                saved_answers = st.session_state.get("quiz_answers", {})
                score = score_quiz(questions, saved_answers)
                total = len(questions)
                percentage = round(score / total * 100) if total else 0
                st.markdown(
                    f'<div class="ff-quiz-score-card"><div class="ff-quiz-score-number">{score}<span>/{total}</span></div>'
                    f'<div><b>{"Excellent work!" if percentage >= 80 else "Good effort — keep practising!" if percentage >= 50 else "Keep going — every attempt helps."}</b>'
                    f'<p>You answered {score} of {total} questions correctly · {percentage}%</p></div></div>',
                    unsafe_allow_html=True,
                )
                st.progress(score / total if total else 0)
                st.markdown("### Review your answers")
                for index, question in enumerate(questions):
                    chosen = saved_answers.get(index)
                    correct_answer = question["correct_answer"]
                    is_correct = chosen == correct_answer
                    status_label = "CORRECT" if is_correct else "REVIEW THIS ONE"
                    status_class = "is-correct" if is_correct else "is-incorrect"
                    chosen_label = f"{chosen}. {question['options'].get(chosen, 'No answer')}" if chosen else "Not answered"
                    correct_label = f"{correct_answer}. {question['options'][correct_answer]}"
                    st.markdown(
                        f'<div class="ff-quiz-review {status_class}"><div class="ff-quiz-review-top"><b>QUESTION {index + 1:02d}</b><span>{status_label}</span></div>'
                        f'<p>{html.escape(str(question["question"]))}</p>'
                        f'<small>Your answer: {html.escape(chosen_label)}</small>'
                        f'<small>Correct answer: {html.escape(correct_label)}</small></div>',
                        unsafe_allow_html=True,
                    )
                    explanation = str(question.get("explanation", "")).strip()
                    if explanation:
                        st.caption("Why: " + explanation)
                if st.button("Try this quiz again", key="retry_lecture_quiz", use_container_width=True):
                    st.session_state["quiz_round"] = int(st.session_state.get("quiz_round", 0)) + 1
                    st.session_state.pop("quiz_submitted", None)
                    st.session_state.pop("quiz_answers", None)
                    st.rerun()

    with flashcard_tab:
        st.markdown(
            '<div class="ff-tool-panel"><div class="ff-tool-kicker">03 · REMEMBER</div>'
            '<h3>Your active-recall deck</h3>'
            '<p>Think of the answer first, reveal it when you are ready, then mark whether you knew it.</p></div>',
            unsafe_allow_html=True,
        )
        number_cards = st.select_slider("Number of flashcards", options=[5, 10, 15], value=5, key="notes_flashcard_count")
        if st.button("Create revision cards  →", key="generate_flashcards", use_container_width=True):
            with st.spinner("Nova is preparing your revision deck…"):
                try:
                    generated_cards = generate_flashcards(lecture_text, number_cards)
                    st.session_state["lecture_flashcards"] = validate_flashcards(generated_cards)
                    st.session_state["flashcard_index"] = 0
                    st.session_state["flashcards_revealed"] = False
                    st.session_state["flashcards_ratings"] = {}
                    st.session_state["flashcards_complete"] = False
                    st.session_state.pop("flashcards_error", None)
                except Exception as error:
                    st.session_state["flashcards_error"] = str(error)
        if st.session_state.get("flashcards_error"):
            st.error(f"Flashcard generation failed: {st.session_state['flashcards_error']}")

        cards = st.session_state.get("lecture_flashcards", [])
        if cards:
            total_cards = len(cards)
            current_index = max(0, min(int(st.session_state.get("flashcard_index", 0)), total_cards - 1))
            ratings = st.session_state.setdefault("flashcards_ratings", {})
            known_count = sum(value == "known" for value in ratings.values())
            review_count = sum(value == "review" for value in ratings.values())
            completed_count = known_count + review_count

            st.markdown(
                f'<div class="ff-flashcard-deck-head"><div><span class="ff-flashcard-eyebrow">NOVA REVISION DECK</span>'
                f'<h3>Remember what matters.</h3><p>Card {current_index + 1} of {total_cards} · Take your time and recall before revealing.</p></div>'
                f'<div class="ff-flashcard-deck-icon">✦</div></div>',
                unsafe_allow_html=True,
            )
            st.progress((current_index + 1) / total_cards, text=f"CARD {current_index + 1:02d} / {total_cards:02d}")

            if st.session_state.get("flashcards_complete"):
                st.markdown(
                    f'<div class="ff-flashcard-complete"><div class="ff-flashcard-complete-icon">✦</div>'
                    f'<div class="ff-flashcard-eyebrow">DECK COMPLETE</div><h3>Revision session finished.</h3>'
                    f'<p>You marked {known_count} cards as known and {review_count} for another look.</p></div>',
                    unsafe_allow_html=True,
                )
                if st.button("Review this deck again", key="flashcards_restart", use_container_width=True):
                    st.session_state["flashcard_index"] = 0
                    st.session_state["flashcards_revealed"] = False
                    st.session_state["flashcards_ratings"] = {}
                    st.session_state["flashcards_complete"] = False
                    st.rerun()
            else:
                card = cards[current_index]
                question = html.escape(str(card.get("question", "Revision prompt")))
                answer = html.escape(str(card.get("answer", "No answer was returned."))).replace("\n", "<br>")
                revealed = bool(st.session_state.get("flashcards_revealed", False))
                rating = ratings.get(str(current_index))
                rating_markup = (
                    f'<span class="ff-flashcard-status is-{rating}">{"KNOWN" if rating == "known" else "REVIEW AGAIN"}</span>'
                    if rating else '<span class="ff-flashcard-status">NOT RATED YET</span>'
                )
                st.markdown(
                    f'<div class="ff-flashcard-face"><div class="ff-flashcard-face-top">'
                    f'<span>✧ &nbsp; PROMPT</span><span>FLASHCARD {current_index + 1:02d}</span></div>'
                    f'<div class="ff-flashcard-question">{question}</div>'
                    f'<div class="ff-flashcard-hint">Pause for a moment. Can you recall it without looking?</div>'
                    f'<div class="ff-flashcard-face-bottom"><span>FRONT OF CARD</span>{rating_markup}</div></div>',
                    unsafe_allow_html=True,
                )
                if revealed:
                    st.markdown(
                        f'<div class="ff-flashcard-answer"><div class="ff-flashcard-answer-top">'
                        f'<span>✦ &nbsp; THE ANSWER</span><span>BACK OF CARD</span></div>'
                        f'<div class="ff-flashcard-answer-copy">{answer}</div></div>',
                        unsafe_allow_html=True,
                    )

                prev_col, reveal_col, next_col = st.columns([1, 1.7, 1], gap="small")
                with prev_col:
                    if st.button("← Previous", key=f"flashcard_prev_{current_index}", use_container_width=True, disabled=current_index == 0):
                        st.session_state["flashcard_index"] = current_index - 1
                        st.session_state["flashcards_revealed"] = False
                        st.rerun()
                with reveal_col:
                    if st.button("Hide answer" if revealed else "Reveal answer", key=f"flashcard_reveal_{current_index}", use_container_width=True, type="primary"):
                        st.session_state["flashcards_revealed"] = not revealed
                        st.rerun()
                with next_col:
                    if st.button("Next →", key=f"flashcard_next_{current_index}", use_container_width=True, disabled=current_index >= total_cards - 1):
                        st.session_state["flashcard_index"] = current_index + 1
                        st.session_state["flashcards_revealed"] = False
                        st.rerun()

                if revealed:
                    st.markdown('<div class="ff-flashcard-rate-label">HOW WELL DID YOU REMEMBER?</div>', unsafe_allow_html=True)
                    review_col, known_col = st.columns(2, gap="small")
                    with review_col:
                        if st.button("↻  Needs another look", key=f"flashcard_rate_review_{current_index}", use_container_width=True):
                            ratings[str(current_index)] = "review"
                            st.session_state["flashcards_ratings"] = ratings
                            if current_index < total_cards - 1:
                                st.session_state["flashcard_index"] = current_index + 1
                                st.session_state["flashcards_revealed"] = False
                            else:
                                st.session_state["flashcards_complete"] = True
                            st.rerun()
                    with known_col:
                        if st.button("✓  I knew this", key=f"flashcard_rate_known_{current_index}", use_container_width=True, type="primary"):
                            ratings[str(current_index)] = "known"
                            st.session_state["flashcards_ratings"] = ratings
                            if current_index < total_cards - 1:
                                st.session_state["flashcard_index"] = current_index + 1
                                st.session_state["flashcards_revealed"] = False
                            else:
                                st.session_state["flashcards_complete"] = True
                            st.rerun()

            st.markdown(
                f'<div class="ff-flashcard-stats"><div><b>{known_count}</b><span>Known</span></div>'
                f'<div><b>{review_count}</b><span>Review again</span></div>'
                f'<div><b>{total_cards - completed_count}</b><span>Not rated</span></div></div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="ff-flashcard-empty"><div class="ff-flashcard-empty-icon">✧</div>'
                '<h3>Your revision cards will appear here</h3><p>Choose how many cards you want, then let Nova build a deck from your uploaded lecture notes.</p></div>',
                unsafe_allow_html=True,
            )


def render_chat(user_id: str) -> None:
    _load_or_create_chat(user_id)
    section_header("AI Study Chat", "A calmer, more natural study conversation with Nova.")
    left, right = st.columns([1, 3.2], gap="large")
    with left:
        render_robot("chat")
        st.markdown(
            '<div class="ff-chat-companion"><b>Nova</b><small>FOCUSFLOW AI COMPANION</small><p>Here to help you understand, plan and revise.</p><span class="ff-chat-status"><i></i> Online and ready</span></div>',
            unsafe_allow_html=True,
        )
        if st.session_state.get("lecture_context"):
            st.success("Lecture notes connected")
        else:
            st.caption("Upload a PDF in AI Lecture Notes to give Nova extra context.")
        if st.button("＋ New conversation", use_container_width=True):
            new_id = create_conversation(user_id)
            st.session_state["chat_conversation_id"] = new_id
            st.session_state["chat_history"] = []
            st.rerun()
        with st.expander("Chat history", expanded=True):
            saved_conversations = list_conversations(user_id, limit=12)
            for saved in saved_conversations:
                label = saved["title"] or "New conversation"
                is_active = saved["id"] == st.session_state.get("chat_conversation_id")
                if st.button(("● " if is_active else "○ ") + label[:38], key=f"ff_conversation_{saved['id']}", use_container_width=True, disabled=is_active):
                    st.session_state["chat_conversation_id"] = saved["id"]
                    st.session_state["chat_history"] = load_chat_messages(user_id, saved["id"])
                    st.rerun()

    with right:
        history = st.session_state.setdefault("chat_history", [])
        st.markdown(
            '<div class="ff-chat-topline"><span class="ff-online-dot"></span> Nova is ready to help <span class="ff-chat-context">Gemini-powered study assistant</span></div>',
            unsafe_allow_html=True,
        )
        if not history:
            st.markdown(
                '<div class="ff-chat-welcome"><b>What are we learning today?</b><p>Ask me to explain a topic, quiz you or help plan your revision.</p></div>',
                unsafe_allow_html=True,
            )
            suggestions = st.columns(3)
            prompts = [
                "Explain my lecture notes",
                "Help me revise for an exam",
                "Break down a difficult concept",
            ]
            for index, (col, prompt) in enumerate(zip(suggestions, prompts)):
                with col:
                    if st.button(prompt, key=f"chat_suggestion_{index}", use_container_width=True):
                        st.session_state["chat_pending_prompt"] = prompt
                        st.rerun()

        for index, entry in enumerate(history):
            render_chat_bubble(entry, index)

        user_message = st.chat_input("Message Nova…")
        pending_prompt = st.session_state.pop("chat_pending_prompt", None)
        message = user_message or pending_prompt
        if message:
            conversation_id = st.session_state["chat_conversation_id"]
            save_chat_message(user_id, conversation_id, "user", message)
            history.append({"role": "user", "content": message, "created_at": datetime.now().isoformat(timespec="minutes")})
            render_chat_bubble(history[-1], len(history) - 1)
            typing_placeholder = st.empty()
            with typing_placeholder.container():
                render_typing_indicator()
            try:
                response = generate_chat_response(
                    message,
                    lecture_text=st.session_state.get("lecture_context", ""),
                    chat_history=history[:-1],
                )
                save_chat_message(user_id, conversation_id, "assistant", response)
                history.append({"role": "assistant", "content": response, "created_at": datetime.now().isoformat(timespec="minutes")})
                typing_placeholder.empty()
                render_chat_bubble(history[-1], len(history) - 1)
            except Exception:
                typing_placeholder.empty()
                fallback = "I couldn’t connect to Gemini just now. Please check your internet connection and private API configuration, then send your message again."
                save_chat_message(user_id, conversation_id, "assistant", fallback)
                history.append({"role": "assistant", "content": fallback, "created_at": datetime.now().isoformat(timespec="minutes")})
            st.rerun()


def render_settings(profile: dict | None, current_daily_hours: float, current_start_time: str, motion_mode: str = "balanced") -> None:
    section_header("Study settings", "Manage your daily capacity, appearance and account details.")
    preview_col, _ = st.columns([1.7, 5.3], gap="small")
    with preview_col:
        if st.button("Replay welcome intro", key="ff-settings-preview-intro", use_container_width=True):
            st.session_state.pop(STARTUP_INTRO_STATE_KEY, None)
            st.rerun()
    left, right = st.columns(2, gap="large")
    with left:
        with st.container(border=True, key="ff-card-6"):
            st.markdown("#### Your study availability")
            st.caption("Use the Light / Dark appearance switch in the sidebar to change the workspace theme.")
            with st.form("study_settings_form"):
                available = st.number_input("Hours available per day", 0.5, 16.0, float(current_daily_hours), 0.5)
                weekly_goal = st.number_input("Weekly study goal (hours)", 1.0, 100.0, float(get_setting("weekly_goal", "15")), 1.0)
                start_time = st.time_input("Suggested study day starts at", value=clock_time.fromisoformat(current_start_time))
                motion_preference = st.selectbox(
                    "Interface motion",
                    options=["balanced", "reduced"],
                    index=0 if motion_mode != "reduced" else 1,
                    format_func=lambda value: "Balanced · elegant motion" if value == "balanced" else "Reduced · minimal movement",
                    key="atelier_motion_preference",
                )
                save = st.form_submit_button("Save settings", use_container_width=True)
            if save:
                set_setting("daily_hours", str(available))
                set_setting("weekly_goal", str(weekly_goal))
                set_setting("daily_start_time", start_time.strftime("%H:%M"))
                set_setting("motion_mode", motion_preference)
                st.success("Your study settings have been saved.")
                st.rerun()
    with right:
        with st.container(border=True, key="ff-card-7"):
            st.markdown("#### Student profile")
            if profile:
                st.write(f"**Name:** {profile.get('name', 'Student')}")
                st.write(f"**Email:** {profile.get('email', 'Not available')}")
                st.caption("Account information is provided by the existing local authentication module.")
            st.markdown("#### AI configuration")
            st.caption("Gemini credentials remain in your local .streamlit/secrets.toml file and are never displayed by this page.")
            st.code('[gemini]\napi_key = "YOUR_PRIVATE_GEMINI_API_KEY"', language="toml")
            st.caption("Add your real key locally. Do not commit the secrets file to GitHub.")


def main() -> None:
    # The cookie controller stays in the entry-point module/session. Avoid
    # putting it in a cached utility module (which can mix users' browser state).
    cookie_controller = None
    if CookieController is not None:
        try:
            cookie_controller = CookieController()
        except Exception:
            cookie_controller = None

    init_app_store()
    st.session_state.setdefault("user_id", None)
    _apply_pending_cookie(cookie_controller)
    _restore_login(cookie_controller)

    if not st.session_state.get("user_id"):
        st.session_state.setdefault("theme_mode", "light")
        guest_theme = st.session_state.get("theme_mode", "light")
        if guest_theme not in {"light", "dark"}:
            guest_theme = "light"
            st.session_state["theme_mode"] = guest_theme
        load_css(guest_theme)
        render_startup_intro()
        render_public_theme_switch()
        show_login(cookie_controller)
        if CookieController is None:
            st.info("Remember me needs the streamlit-cookies-controller dependency. Install requirements.txt to enable it.")
        return

    user_id = str(st.session_state["user_id"])
    DATA_DIR.mkdir(exist_ok=True)
    user_db_dir = DATA_DIR / user_id
    user_db_dir.mkdir(parents=True, exist_ok=True)
    # Preserve the original per-user SQLite design; the existing databases are
    # used in place and are never packaged or copied by this upgrade.
    db_module.set_db_path(user_db_dir / "study_planner.db")
    init_db()

    profile = get_profile(user_id)
    saved_theme = get_setting("theme_mode", "light")
    if st.session_state.get("theme_mode") not in {"light", "dark"}:
        st.session_state["theme_mode"] = saved_theme if saved_theme in {"light", "dark"} else "light"
    saved_motion_mode = get_setting("motion_mode", "balanced")
    if saved_motion_mode not in {"balanced", "reduced"}:
        saved_motion_mode = "balanced"
    load_css(st.session_state.get("theme_mode", "light"), saved_motion_mode)
    render_startup_intro()

    daily_hours = float(get_setting("daily_hours", "3"))
    daily_start_time = get_setting("daily_start_time", "09:00")
    weekly_goal = float(get_setting("weekly_goal", "15"))
    pending = list_tasks("pending")
    completed = list_tasks("completed")
    all_tasks = list_tasks(None)
    scored = score_tasks(pending, completed, all_tasks)
    logs = list_study_logs()
    consistency = get_daily_study_consistency(days=28)
    subject_daily = get_subject_daily_hours(days=14)
    subject_stats = get_subject_performance()
    recent_subject_hours = get_recent_subject_hours(days=7)
    reminders = get_due_reminders(days_ahead=7)
    streak = get_study_streak()
    weak_subject = min(subject_stats, key=lambda row: row["completion_rate"])["subject"] if subject_stats else "None"
    recommendation, recommendation_message, recommendation_reasons = recommend_next_task(
        scored, weak_subject, recent_subject_hours
    )
    risky_tasks = rank_delay_risk_tasks(scored, limit=8)
    coach_message = generate_focus_message(recommendation, weak_subject, recent_subject_hours, risky_tasks)
    upcoming = sorted(
        [task for task in pending if date.fromisoformat(task["deadline"]) <= date.today() + timedelta(days=14)],
        key=lambda row: row["deadline"],
    )

    nav_items = [
        "Dashboard", "My Study Plan", "Calendar", "Focus Sessions",
        "Progress Analytics", "AI Lecture Notes", "AI Study Chat", "Study Settings",
    ]
    st.session_state.setdefault("navigation_page", "Dashboard")
    with st.sidebar:
        st.markdown('<div class="ff-sidebar-brand"><div class="ff-sidebar-logo">✦</div><div><b>FocusFlow AI</b><small>STUDENT WORKSPACE</small></div></div>', unsafe_allow_html=True)
        st.markdown(f'<div class="ff-sidebar-user"><div class="ff-avatar">{html.escape((profile or {}).get("name", "S")[:1].upper())}</div><div><b>{html.escape((profile or {}).get("name", "Student"))}</b><small>{html.escape((profile or {}).get("email", "Personal study space"))}</small></div></div>', unsafe_allow_html=True)
        with st.container(key="ff-sidebar-logout"):
            logout_clicked = st.button("Log out", key="ff-logout-button", icon=":material/logout:", use_container_width=True)
        st.markdown('<div class="ff-sidebar-label">WORKSPACE</div>', unsafe_allow_html=True)
        nav_icons = {
            "Dashboard": ":material/space_dashboard:", "My Study Plan": ":material/checklist:",
            "Calendar": ":material/calendar_month:", "Focus Sessions": ":material/timer:",
            "Progress Analytics": ":material/insights:", "AI Lecture Notes": ":material/auto_stories:",
            "AI Study Chat": ":material/forum:", "Study Settings": ":material/tune:",
        }
        selected_page = st.session_state.get("navigation_page", "Dashboard")
        if selected_page not in nav_items:
            selected_page = "Dashboard"
            st.session_state["navigation_page"] = selected_page
        for page in nav_items:
            nav_key = page.lower().replace(" ", "-")
            is_active = selected_page == page
            with st.container(key=f"ff-nav-{nav_key}-{'active' if is_active else 'idle'}"):
                if st.button(page, key=f"ff-nav-button-{nav_key}", icon=nav_icons[page], use_container_width=True):
                    st.session_state["navigation_page"] = page
                    st.rerun()

        st.markdown('<div class="ff-sidebar-appearance-label">APPEARANCE</div>', unsafe_allow_html=True)
        current_theme = st.session_state.get("theme_mode", "light")
        theme_light, theme_dark = st.columns(2, gap="small")
        with theme_light:
            with st.container(key=f"ff-theme-light-{'active' if current_theme == 'light' else 'idle'}"):
                if st.button("Light", key="ff-theme-light-button", icon=":material/light_mode:", use_container_width=True):
                    st.session_state["theme_mode"] = "light"
                    set_setting("theme_mode", "light")
                    st.rerun()
        with theme_dark:
            with st.container(key=f"ff-theme-dark-{'active' if current_theme == 'dark' else 'idle'}"):
                if st.button("Dark", key="ff-theme-dark-button", icon=":material/dark_mode:", use_container_width=True):
                    st.session_state["theme_mode"] = "dark"
                    set_setting("theme_mode", "dark")
                    st.rerun()

        st.markdown('<div class="ff-sidebar-footer"><span class="ff-online-dot"></span> Your learning space is ready<br><small>Plan smarter. Learn better.</small></div>', unsafe_allow_html=True)
        if logout_clicked:
            token = st.session_state.get("_ff_session_token")
            if not token and cookie_controller is not None:
                try:
                    token = (cookie_controller.getAll() or {}).get(SESSION_COOKIE_NAME)
                except Exception:
                    token = None
            revoke_persistent_session(token)
            for key in list(st.session_state.keys()):
                if key.startswith("_ff_") or key in {
                    "user_id", "user_name", "navigation_page", "chat_history", "lecture_context",
                    "lecture_filename", "chat_conversation_id", "theme_mode", "focus_started_at",
                    "focus_task_id", "focus_subject",
                }:
                    st.session_state.pop(key, None)
            # do not replay the welcome intro straight after logging out
            st.session_state[STARTUP_INTRO_STATE_KEY] = STARTUP_INTRO_VERSION
            st.session_state["user_id"] = None
            st.session_state[PENDING_COOKIE_KEY] = {"op": "remove"}
            st.rerun()

    render_atelier_topbar(profile, selected_page)

    achievement_message = st.session_state.pop("_ff_achievement", None)
    if achievement_message:
        st.toast("✦ " + str(achievement_message), icon="🏆")
        st.markdown(
            f'<div class="ff-achievement-burst">{html.escape(str(achievement_message))}</div>',
            unsafe_allow_html=True,
        )

    # Page-specific views continue to use existing task, scheduler, analytics,
    # notes and Gemini functions.
    page_box = st.container(key=f"ff-page-{selected_page.lower().replace(' ', '-')}")
    with page_box:
        _render_selected_page(
            selected_page, profile, pending, completed, all_tasks, scored, logs, consistency, streak,
            recommendation, recommendation_message, coach_message, upcoming, daily_hours, daily_start_time,
            weekly_goal, subject_stats, subject_daily, recent_subject_hours, risky_tasks, weak_subject,
            user_id, saved_motion_mode,
        )


def _render_selected_page(
    selected_page, profile, pending, completed, all_tasks, scored, logs, consistency, streak,
    recommendation, recommendation_message, coach_message, upcoming, daily_hours, daily_start_time,
    weekly_goal, subject_stats, subject_daily, recent_subject_hours, risky_tasks, weak_subject,
    user_id, saved_motion_mode,
) -> None:
    """Draw the page chosen in the sidebar (unchanged page functions)."""
    if selected_page == "Dashboard":
        render_dashboard(profile, pending, completed, all_tasks, scored, logs, consistency, streak, recommendation, recommendation_message, coach_message, upcoming, daily_hours, daily_start_time, weekly_goal)
    elif selected_page == "My Study Plan":
        render_study_plan(pending, all_tasks, scored, daily_hours, daily_start_time)
    elif selected_page == "Calendar":
        render_calendar(pending, completed, scored, daily_hours, daily_start_time)
    elif selected_page == "Focus Sessions":
        render_focus_sessions(pending, all_tasks, recommendation, recommendation_message, logs)
    elif selected_page == "Progress Analytics":
        render_analytics(all_tasks, pending, completed, scored, logs, consistency, subject_stats, subject_daily, recent_subject_hours, risky_tasks, coach_message, weak_subject, daily_hours)
    elif selected_page == "AI Lecture Notes":
        render_lecture_notes()
    elif selected_page == "AI Study Chat":
        render_chat(user_id)
    elif selected_page == "Study Settings":
        render_settings(profile, daily_hours, daily_start_time, saved_motion_mode)


if __name__ == "__main__":
    main()
