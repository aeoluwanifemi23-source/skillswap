# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Small shared helpers: CSRF protection and the login_required decorator."""
import hmac
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for


def csrf_token():
    """Return this visitor's CSRF token, creating one the first time it is needed.

    The token lives in the signed session cookie. Every form on the site includes it
    as a hidden field, so a form on some other website cannot post on the user's behalf.
    """
    token = session.get("csrf_token")
    if token is None:
        token = secrets.token_hex(32)
        session["csrf_token"] = token
    return token


def verify_csrf():
    """Reject a state-changing request unless it carries the correct CSRF token."""
    expected = session.get("csrf_token")
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    # compare_digest compares in constant time, which avoids leaking information through timing
    if not expected or not sent or not hmac.compare_digest(expected, sent):
        abort(400, description="Your form expired or could not be verified. Refresh the page and try again.")


def login_required(view):
    """Send visitors who are not logged in to the login page (used from Phase 3 onward)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("user_id") is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")


def has_control_characters(text, allow_newlines=False):
    """True if the text contains invisible control characters (a crafted request can send them even though a form can't)."""
    allowed = ("\n", "\r", "\t") if allow_newlines else ()
    return any(ord(char) < 32 and char not in allowed for char in text)


def validate_display_name(display_name, errors):
    """Display names are 1 to 50 characters with no control characters. Adds a message to `errors` if not."""
    if not 1 <= len(display_name) <= 50 or has_control_characters(display_name):
        errors["display_name"] = "Display name must be between 1 and 50 characters, with no special control characters."


def validate_registration(username, display_name, password, confirmation):
    """Check the registration form on the server. Returns {field: message} (empty means valid).

    Browsers also check these rules, but a browser check can be bypassed, so the server must repeat it.
    """
    errors = {}
    if not USERNAME_PATTERN.match(username):
        errors["username"] = "Use 3 to 30 characters: letters, numbers, and underscores only."
    validate_display_name(display_name, errors)
    if not 8 <= len(password) <= 128:
        errors["password"] = "Password must be between 8 and 128 characters."
    elif password != confirmation:
        errors["confirmation"] = "The two passwords don't match."
    return errors


def validate_profile(display_name, bio):
    """Check the edit-profile form. Returns {field: message} (empty means valid)."""
    errors = {}
    validate_display_name(display_name, errors)
    if len(bio) > 500 or has_control_characters(bio, allow_newlines=True):
        errors["bio"] = "Bio must be 500 characters or fewer, with no special control characters."
    return errors


def find_matches(db, user_id):
    """Find members whose skills complement this member's, using only real database rows.

    Two questions are asked of the user_skills table:
      1. Who TEACHES something I want to LEARN?
      2. Who wants to LEARN something I TEACH?
    A member who appears in both answers is a "mutual" match: they can swap.
    Members are never matched with themselves (the user_id != ? checks).

    Returns a dict with three ranked lists (mutual, teaches_you_only, wants_from_you_only)
    plus by_id, which looks a member up by id.
    """
    columns = "users.id AS user_id, users.username, users.display_name, users.bio, skills.name AS skill"

    teaches_you = db.execute(
        f"SELECT {columns} FROM user_skills AS mine "
        "JOIN user_skills AS theirs ON theirs.skill_id = mine.skill_id AND theirs.skill_type = 'teach' "
        "JOIN users ON users.id = theirs.user_id "
        "JOIN skills ON skills.id = mine.skill_id "
        "WHERE mine.user_id = ? AND mine.skill_type = 'learn' AND theirs.user_id != ? "
        "ORDER BY skills.name", user_id, user_id)

    wants_from_you = db.execute(
        f"SELECT {columns} FROM user_skills AS mine "
        "JOIN user_skills AS theirs ON theirs.skill_id = mine.skill_id AND theirs.skill_type = 'learn' "
        "JOIN users ON users.id = theirs.user_id "
        "JOIN skills ON skills.id = mine.skill_id "
        "WHERE mine.user_id = ? AND mine.skill_type = 'teach' AND theirs.user_id != ? "
        "ORDER BY skills.name", user_id, user_id)

    # Combine both answers into one entry per member
    people = {}
    for rows, key in ((teaches_you, "teaches_you"), (wants_from_you, "wants_from_you")):
        for row in rows:
            person = people.setdefault(row["user_id"], {
                "id": row["user_id"], "username": row["username"], "display_name": row["display_name"],
                "bio": row["bio"], "teaches_you": [], "wants_from_you": []})
            person[key].append(row["skill"])

    # More shared skills ranks higher. Ties are broken by name, then id, so the order never jumps around.
    ranked = sorted(people.values(), key=lambda p: (
        -(len(p["teaches_you"]) + len(p["wants_from_you"])), p["display_name"].lower(), p["id"]))

    return {
        "mutual": [p for p in ranked if p["teaches_you"] and p["wants_from_you"]],
        "teaches_you_only": [p for p in ranked if p["teaches_you"] and not p["wants_from_you"]],
        "wants_from_you_only": [p for p in ranked if p["wants_from_you"] and not p["teaches_you"]],
        "by_id": people,
    }


def escape_like(text):
    """Make user text safe to use inside a LIKE pattern, so % and _ are searched for literally."""
    return text.replace("!", "!!").replace("%", "!%").replace("_", "!_")


# ---------------------------------------------------------------------------
# Exchange rules (Phase 5): swap requests, sessions, reviews
# ---------------------------------------------------------------------------

def check_request_action(action, status, role):
    """Decide whether a request may change state. Returns None if allowed, else (http_code, message).

    The only legal moves are:
      pending  -> accepted   (the receiver accepts)
      pending  -> declined   (the receiver declines)
      pending  -> cancelled  (the sender withdraws it)
      accepted -> cancelled  (either person, if no session has been completed: checked in app.py)
    Declined and cancelled are final. `role` is "sender" or "receiver".
    """
    if action in ("accept", "decline"):
        if role != "receiver":
            return 403, "Only the person who received a request can accept or decline it."
        if status != "pending":
            return 409, "This request has already been answered."
    elif action == "cancel":
        if status == "pending" and role != "sender":
            return 403, "Only the sender can withdraw a pending request. You can decline it instead."
        if status not in ("pending", "accepted"):
            return 409, "This request can no longer be cancelled."
    else:
        return 404, "Unknown action."
    return None


def validate_swap_message(message):
    """The optional note sent with a swap request: 500 characters at most."""
    if len(message) > 500 or has_control_characters(message, allow_newlines=True):
        return {"message": "The message must be 500 characters or fewer, with no special control characters."}
    return {}


def validate_session_form(topic, when_text, now=None):
    """Check the schedule-a-session form. Returns (scheduled_at string, errors).

    The browser sends a time like 2026-11-03T15:30. It is stored as 2026-11-03 15:30.
    A session cannot be scheduled in the past or more than a year ahead.
    """
    now = now or datetime.now()
    errors = {}
    if not 1 <= len(topic) <= 100 or has_control_characters(topic):
        errors["topic"] = "Give the session a topic of 1 to 100 characters."
    scheduled_at = None
    try:
        scheduled = datetime.strptime(when_text, "%Y-%m-%dT%H:%M")
    except ValueError:
        errors["scheduled_at"] = "Choose a valid date and time."
    else:
        if scheduled < now:
            errors["scheduled_at"] = "Choose a time that hasn't passed yet."
        elif scheduled > now + timedelta(days=365):
            errors["scheduled_at"] = "Choose a date within the next year."
        else:
            scheduled_at = scheduled.strftime("%Y-%m-%d %H:%M")
    return scheduled_at, errors


def validate_review_form(rating_text, comment):
    """Check the review form. Returns (rating or None, errors)."""
    errors = {}
    rating = None
    if rating_text in ("1", "2", "3", "4", "5"):
        rating = int(rating_text)
    else:
        errors["rating"] = "Choose a rating from 1 to 5."
    if len(comment) > 500 or has_control_characters(comment, allow_newlines=True):
        errors["comment"] = "The comment must be 500 characters or fewer, with no special control characters."
    return rating, errors
