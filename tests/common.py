# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Shared test setup: one throwaway database and one imported app for every test file."""
import os
import sys
import tempfile

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)
os.chdir(PROJECT_DIR)

# Point the app at a temporary database BEFORE importing it, so your real skillswap.db is never touched
TEST_DB = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["SKILLSWAP_DB"] = TEST_DB
os.environ["SECRET_KEY"] = "test-only-key"

from init_db import init_database, init_postgres  # noqa: E402

# Set TEST_DATABASE_URL to run the same tests on PostgreSQL. The tests DELETE ALL DATA in it.
os.environ.pop("DATABASE_URL", None)
POSTGRES_URL = os.environ.get("TEST_DATABASE_URL")
if POSTGRES_URL:
    os.environ["DATABASE_URL"] = POSTGRES_URL
    init_postgres(POSTGRES_URL)
else:
    init_database(TEST_DB)

import app as skillswap  # noqa: E402


# A throwaway route that changes data, so CSRF protection can be tested directly
@skillswap.app.route("/_test_post", methods=["POST"])
def _test_post():
    return "accepted"


db = skillswap.db


def add_user(name):
    """Insert a bare user row (no password worth using) and return its id."""
    db.execute("INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)", name, name, "hash")
    return db.execute("SELECT id FROM users WHERE username = ?", name)[0]["id"]


def skill_id(name):
    return db.execute("SELECT id FROM skills WHERE name = ?", name)[0]["id"]


def reset_members():
    """Empty every member-related table so a test starts from a known state."""
    for table in ("reviews", "learning_sessions", "swap_requests", "user_skills", "users"):
        db.execute(f"DELETE FROM {table}")


def give_skills(user_id, teach=(), learn=()):
    """Attach catalogue skills (by name) to a user as teach or learn."""
    for names, kind in ((teach, "teach"), (learn, "learn")):
        for name in names:
            db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, ?)", user_id, skill_id(name), kind)


def login_as(client, user_id):
    """Put a user into the test browser's session (skips the login form, which other tests cover)."""
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def submit(client, path, data=None, follow=False):
    """POST a form with a valid CSRF token, whether or not the client is logged in."""
    with client.session_transaction() as sess:
        sess["csrf_token"] = "test-csrf-token"
    payload = dict(data or {})
    payload["csrf_token"] = "test-csrf-token"
    return client.post(path, data=payload, follow_redirects=follow)


def make_swap(sender, receiver, offered, requested, status="pending", message=""):
    """Insert a swap request directly (skill names, not ids) and return its id."""
    return db.execute(
        "INSERT INTO swap_requests (sender_id, receiver_id, offered_skill_id, requested_skill_id, status, message) "
        "VALUES (?, ?, ?, ?, ?, ?)", sender, receiver, skill_id(offered), skill_id(requested), status, message)


def make_session(request_id, topic="Intro", when="2030-01-15 10:00", status="scheduled", sender_ok=0, receiver_ok=0):
    """Insert a learning session directly and return its id."""
    return db.execute(
        "INSERT INTO learning_sessions (request_id, scheduled_at, topic, status, confirmed_by_sender, confirmed_by_receiver) "
        "VALUES (?, ?, ?, ?, ?, ?)", request_id, when, topic, status, sender_ok, receiver_ok)
