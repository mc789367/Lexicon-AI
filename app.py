"""Streamlit interface for the authenticated Vector Voyager game."""

import html
import os

import streamlit as st
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from ai_hints import (
    HintServiceError,
    api_key_source_status,
    generate_hint,
    resolve_api_key,
)
from auth import authenticate_user, register_user
from categories import CATEGORIES, category_ids
from embeddings import load_embeddings
from game import MAX_HINTS, Game
from scores import best_score, recent_scores, record_score

st.set_page_config(
    page_title="Vector Voyager",
    page_icon="🧭",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .stApp {
        background:
            radial-gradient(ellipse at 10% 0%, #172443 0%, transparent 36%),
            radial-gradient(ellipse at 92% 8%, #211942 0%, transparent 32%),
            #0B1020;
        color: #E5EDF8;
    }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stMain"] { background: transparent; }
    .block-container { max-width: 1280px; padding-top: 2rem; }
    [data-testid="stMetric"] {
        background: #151D30;
        border: 1px solid #293650;
        border-radius: 16px;
        padding: 18px 20px;
    }
    [data-testid="stMetricLabel"] { color: #9BAAC2; }
    [data-testid="stMetricValue"] { color: #E5EDF8; }
    [data-testid="stProgressBar"] > div > div {
        background: linear-gradient(90deg, #22D3EE, #8B5CF6);
    }
    .voyager-card {
        background: linear-gradient(145deg, #18233A, #121A2B);
        border: 1px solid #293650;
        border-radius: 18px;
        padding: 22px;
        min-height: 158px;
        margin-bottom: 12px;
    }
    .voyager-card.selected {
        border: 1px solid #22D3EE;
        box-shadow: 0 0 22px #22D3EE20;
    }
    .voyager-icon { font-size: 1.8rem; }
    .voyager-card h3 { margin: 10px 0 4px; color: #F1F5FC; }
    .voyager-card p { color: #9BAAC2; margin-bottom: 0; }
    .eyebrow {
        color: #22D3EE;
        font-size: .78rem;
        font-weight: 700;
        letter-spacing: .16em;
        text-transform: uppercase;
    }
    .beacon-card {
        background: linear-gradient(120deg, #172A42, #211B3C);
        border: 1px solid #354466;
        border-radius: 18px;
        padding: 22px 24px;
        margin: 12px 0 20px;
    }
    .beacon-word { font-size: 1.7rem; font-weight: 750; color: #E9F7FF; }
    .beacon-meta { color: #A8B9D2; }
    .temperature {
        display: inline-block;
        border-radius: 999px;
        padding: 4px 11px;
        font-size: .8rem;
        font-weight: 750;
        background: #273248;
        color: #CBD5E1;
    }
    .temperature.warm { background: #4B3718; color: #FBBF24; }
    .temperature.hot { background: #16483E; color: #6EE7B7; }
    .result-card {
        background: #151D30;
        border: 1px solid #34415C;
        border-radius: 18px;
        padding: 24px;
        margin: 18px 0;
    }
    .hint-card {
        background: #151D30;
        border: 1px solid #293650;
        border-radius: 14px;
        padding: 14px 16px;
        margin: 10px 0;
        color: #E5EDF8;
    }
    div.stButton > button[kind="primary"] {
        background: linear-gradient(100deg, #0891B2, #6D48CC);
        border: 0;
        border-radius: 12px;
        min-height: 46px;
        font-weight: 700;
    }
    div.stButton > button {
        border-radius: 10px;
        border-color: #35415B;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_collections():
    settings = st.secrets["mongo"]
    client = MongoClient(settings["uri"], serverSelectionTimeoutMS=5000)
    database = client[settings["database"]]
    users = database["users"]
    scores = database["scores"]
    users.create_index("username", unique=True)
    users.create_index("email", unique=True)
    scores.create_index([("username", 1), ("game_id", 1)], unique=True)
    return users, scores


@st.cache_resource
def get_embeddings():
    return load_embeddings()


def get_groq_api_key():
    return resolve_api_key(st.secrets, os.environ)


def render_authentication():
    st.markdown('<p class="eyebrow">LINGUALAB · WORD DISCOVERY</p>', unsafe_allow_html=True)
    st.title("🧭 Vector Voyager")
    st.caption("Follow meaning. Find the hidden word.")
    page = st.radio("Account", ("Log in", "Sign up"), horizontal=True)
    if page == "Sign up":
        st.subheader("Create your account")
        with st.form("signup"):
            username = st.text_input("Username")
            email = st.text_input("Email address")
            password = st.text_input("Password", type="password")
            confirmation = st.text_input("Confirm password", type="password")
            submitted = st.form_submit_button("Create account", type="primary")
        if submitted:
            if password != confirmation:
                st.error("Passwords do not match.")
            else:
                try:
                    users, _ = get_collections()
                    success, message = register_user(
                        users, username, email, password
                    )
                except PyMongoError:
                    st.error("Unable to reach the account service. Please try again.")
                else:
                    (st.success if success else st.error)(message)
    else:
        st.subheader("Welcome back")
        with st.form("login"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Log in", type="primary")
        if submitted:
            try:
                users, _ = get_collections()
                logged_in_username = authenticate_user(users, username, password)
            except PyMongoError:
                st.error("Unable to reach the account service. Please try again.")
            else:
                if logged_in_username:
                    st.session_state["username"] = logged_in_username
                    st.rerun()
                else:
                    st.error("Invalid username or password.")


def render_recent_scores(scores, username):
    try:
        records = recent_scores(scores, username)
    except PyMongoError:
        st.error("Your recent scores are temporarily unavailable.")
        return
    if records:
        st.subheader("Your recent voyages")
        st.dataframe(
            [
                {
                    "Category": CATEGORIES.get(
                        record["category"], {"name": record["category"]}
                    )["name"],
                    "Outcome": record["outcome"].title(),
                    "Score": record["score"],
                    "Guesses": record["guesses_used"],
                    "Date": record["created_at"].strftime("%b %d, %Y"),
                }
                for record in records
            ],
            hide_index=True,
            use_container_width=True,
        )


def start_game(category, embeddings):
    st.session_state["game"] = Game.new(category, embeddings)
    st.session_state["selected_category"] = category
    st.session_state["hints_used"] = 0
    st.session_state["hint_history"] = []


def render_hint_panel(game):
    st.markdown('<p class="eyebrow">AI HINT ASSISTANT</p>', unsafe_allow_html=True)
    st.subheader("Need a nudge?")
    count_column, penalty_column = st.columns(2)
    count_column.metric("Hints remaining", f"{MAX_HINTS - game.hints_used} / {MAX_HINTS}")
    penalty_column.metric("Win score penalty", f"-{game.hint_penalty} pts")

    if st.button(
        "Get AI hint",
        key="get-ai-hint",
        use_container_width=True,
        disabled=game.status != "playing" or game.hints_used >= MAX_HINTS,
    ):
        api_key = get_groq_api_key()
        if not api_key or not api_key.strip():
            sources = api_key_source_status(st.secrets, os.environ)
            status = " · ".join(
                f"{name}: {'present' if present else 'missing'}"
                for name, present in sources.items()
            )
            st.error("Groq API key is not available to this running app.")
            st.caption(f"Key locations checked (presence only): {status}")
        else:
            try:
                with st.spinner("Finding a clue..."):
                    clue = generate_hint(
                        api_key,
                        game.target,
                        CATEGORIES[game.category]["name"],
                        [entry["word"] for entry in game.history],
                        [entry["text"] for entry in game.hints],
                    )
                    game.add_hint(clue)
            except HintServiceError as error:
                st.error(str(error))
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["hints_used"] = game.hints_used
                st.session_state["hint_history"] = list(game.hints)
                st.rerun()

    for number, hint in enumerate(game.hints, start=1):
        clue = html.escape(hint["text"])
        difficulty = html.escape(hint["difficulty"])
        st.markdown(
            '<div class="hint-card">'
            f'<div class="eyebrow">HINT {number} · {difficulty.upper()}</div>'
            f'<p>{clue}</p></div>',
            unsafe_allow_html=True,
        )


def save_finished_game(game, scores, username):
    if game.status == "playing" or game.saved:
        return
    try:
        record_score(scores, username, game.to_score_record())
    except PyMongoError:
        st.error("Game finished, but its score could not be saved. It will retry.")
    else:
        game.saved = True


def render_category_picker(embeddings, scores, username):
    st.markdown('<p class="eyebrow">CHOOSE YOUR WORLD</p>', unsafe_allow_html=True)
    st.header("Where will your next discovery begin?")
    st.write("Pick a category, then follow the semantic trail to the hidden word.")
    selected = st.session_state.setdefault("selected_category", category_ids()[0])
    columns = st.columns(len(CATEGORIES))
    for column, (category, details) in zip(columns, CATEGORIES.items()):
        active = category == selected
        card_class = "voyager-card selected" if active else "voyager-card"
        with column:
            st.markdown(
                f'<div class="{card_class}">'
                f'<div class="voyager-icon">{details["icon"]}</div>'
                f'<h3>{details["name"]}</h3>'
                f'<p>{details["description"]}</p></div>',
                unsafe_allow_html=True,
            )
            if st.button(
                "Selected" if active else "Choose",
                key=f"category-{category}",
                use_container_width=True,
            ) and not active:
                st.session_state["selected_category"] = category
                st.rerun()
    st.write("")
    if st.button("Start game  →", type="primary", use_container_width=True):
        start_game(selected, embeddings)
        st.rerun()
    try:
        high_score = best_score(scores, username)
    except PyMongoError:
        st.error("Your saved scores are temporarily unavailable.")
    else:
        if high_score is not None:
            st.caption(f"Personal best · {high_score:,} points")
    render_recent_scores(scores, username)


def temperature_badge(temperature):
    return (
        f'<span class="temperature {temperature}">'
        f'{temperature.title()}</span>'
    )


def render_game(game, embeddings, scores, username):
    st.session_state["hints_used"] = game.hints_used
    st.session_state["hint_history"] = list(game.hints)
    st.markdown('<p class="eyebrow">ACTIVE VOYAGE</p>', unsafe_allow_html=True)
    category_name = CATEGORIES[game.category]["name"]
    header, action = st.columns([5, 1])
    with header:
        st.header(f"{CATEGORIES[game.category]['icon']}  {category_name}")
    with action:
        if st.button("New game", use_container_width=True):
            st.session_state.pop("game", None)
            st.session_state["hints_used"] = 0
            st.session_state["hint_history"] = []
            st.rerun()

    st.markdown(
        '<div class="beacon-card">'
        '<div class="eyebrow">YOUR STARTING BEACON</div>'
        f'<div class="beacon-word">{game.beacon.title()}</div>'
        '<div class="beacon-meta">'
        f'Cosine similarity to the hidden word: '
        f'<strong>{game.beacon_similarity:.3f}</strong>'
        f' &nbsp; {temperature_badge(game.temperature(game.beacon_similarity))}'
        '</div></div>',
        unsafe_allow_html=True,
    )

    best = game.best_guess()
    current = game.history[-1] if game.history else None
    remaining, best_column, latest_column = st.columns(3)
    remaining.metric("Guesses remaining", f"{game.guesses_left} / 20")
    best_column.metric(
        "Best similarity",
        "—" if best is None else f"{best['similarity']:.3f}",
        None if best is None else best["word"].title(),
    )
    latest_column.metric(
        "Latest similarity",
        "—" if current is None else f"{current['similarity']:.3f}",
        None if current is None else current["word"].title(),
    )

    if current is not None:
        st.progress(
            max(0.0, min(1.0, current["similarity"])),
            text="Cosine similarity · this is a semantic score, not a probability",
        )
        st.markdown(
            f'{temperature_badge(current["temperature"])} &nbsp; '
            f'{current["trend"].title()} vs '
            f'{"beacon" if len(game.history) == 1 else "previous guess"}'
            f' ({current["delta"]:+.3f})',
            unsafe_allow_html=True,
        )

    guess_column, hint_column = st.columns([1.2, 1])
    with guess_column:
        if game.status == "playing":
            with st.form("guess", clear_on_submit=True):
                word = st.text_input("Enter one English word", placeholder="e.g. glacier")
                submitted = st.form_submit_button("Guess  →", type="primary")
            if submitted:
                kind, message = game.guess(word, embeddings)
                if kind in ("invalid", "unsupported", "repeat", "over"):
                    st.warning(message)
                elif kind == "win":
                    st.success(message)
                elif kind == "loss":
                    st.error(message)
                else:
                    st.info(message)
                st.rerun()
            if st.button("Give up", key="give-up"):
                kind, message = game.surrender()
                st.warning(message)
                st.rerun()
    with hint_column:
        render_hint_panel(game)

    if game.status != "playing":
        save_finished_game(game, scores, username)
        heading = {
            "won": "Voyage complete — you found it!",
            "lost": "Voyage ended — keep exploring.",
            "surrendered": "Voyage surrendered.",
        }[game.status]
        st.markdown(
            '<div class="result-card">'
            f'<p class="eyebrow">{game.status.upper()}</p>'
            f'<h2>{heading}</h2>'
            f'<p>The hidden word was <strong>{game.target.title()}</strong>.</p>'
            f'<h1>{game.score:,} <small>points</small></h1>'
            '</div>',
            unsafe_allow_html=True,
        )
        parts = game.score_parts()
        if parts:
            st.caption(
                "Score breakdown · "
                + " · ".join(f"{label}: {value:,}" for label, value in parts)
            )
        if game.saved:
            st.caption("Result saved to your account.")
    elif current is None:
        st.caption("Your first guess will be compared with the starting beacon.")

    if game.history:
        st.subheader("Guess history")
        order = st.radio(
            "Order guesses",
            ("Highest similarity", "Chronological"),
            horizontal=True,
            label_visibility="collapsed",
            key="history-order",
        )
        sorted_guesses = game.ordered_history(
            "chronological" if order == "Chronological" else "similarity"
        )
        st.dataframe(
            [
                {
                    "#": entry["number"],
                    "Word": (
                        f"★ {entry['word'].title()}"
                        if entry is best
                        else entry["word"].title()
                    ),
                    "Cosine similarity": round(entry["similarity"], 3),
                    "Temperature": entry["temperature"].title(),
                    "Change": f"{entry['delta']:+.3f}",
                    "Trend": entry["trend"].title(),
                }
                for entry in sorted_guesses
            ],
            hide_index=True,
            use_container_width=True,
        )


if "username" not in st.session_state:
    render_authentication()
    st.stop()

username = st.session_state["username"]
st.sidebar.markdown(f"**Voyager** · {username}")
if st.sidebar.button("Log out"):
    for key in ("username", "game", "feedback", "hints_used", "hint_history"):
        st.session_state.pop(key, None)
    st.rerun()

title, tagline = st.columns([3, 5])
with title:
    st.markdown('<p class="eyebrow">LINGUALAB · SEMANTIC WORD GAME</p>', unsafe_allow_html=True)
    st.title("🧭 Vector Voyager")
with tagline:
    st.markdown("")
    st.markdown("")
    st.caption("Follow meaning. Find the hidden word.")

try:
    embeddings = get_embeddings()
except (FileNotFoundError, ValueError) as error:
    st.error(str(error))
    st.stop()

try:
    _, score_collection = get_collections()
except PyMongoError:
    st.error("Unable to reach the account service. Please check your connection.")
    st.stop()

if "game" in st.session_state:
    render_game(st.session_state["game"], embeddings, score_collection, username)
else:
    render_category_picker(embeddings, score_collection, username)
