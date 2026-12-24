# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""SkillSwap: a peer-to-peer skill exchange (CS50 final project)."""
import os
import secrets
from datetime import datetime

from cs50 import SQL
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import (check_request_action, csrf_token, escape_like, find_matches, login_required, validate_profile,
                     validate_registration, validate_review_form, validate_session_form, validate_swap_message,
                     verify_csrf)
from init_db import connect_postgres

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.environ.get("SKILLSWAP_DB", os.path.join(BASE_DIR, "skillswap.db"))

# DATABASE_URL is set on the hosted site and points at PostgreSQL. Without it, the app uses the local SQLite file.
if os.environ.get("DATABASE_URL"):
    db = connect_postgres(os.environ["DATABASE_URL"])
else:
    # cs50.SQL refuses to open a file that does not exist, so fail early with a clear instruction.
    if not os.path.exists(DATABASE):
        raise SystemExit("Database not found. Create it first by running: python init_db.py")
    db = SQL(f"sqlite:///{DATABASE}")  # cs50.SQL turns on foreign-key enforcement for us


def load_secret_key():
    """Read the key that signs login cookies. It is never written in the source code.

    Order: the SECRET_KEY environment variable, then a .secret_key file (git-ignored),
    which is created with a random value on first run.
    """
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    path = os.path.join(BASE_DIR, ".secret_key")
    if os.path.exists(path):
        with open(path) as file:
            return file.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w") as file:
        file.write(key)
    os.chmod(path, 0o600)
    return key


app = Flask(__name__)
app.config["SECRET_KEY"] = load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True   # JavaScript cannot read the session cookie
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # browsers will not send it on cross-site form posts
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # forms are tiny: refuse anything bigger than 64 KB
# Set SKILLSWAP_SECURE_COOKIES=1 when the site is served over HTTPS so the cookie never travels over plain HTTP.
# It is off by default because it would stop login from working on plain-HTTP local runs.
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SKILLSWAP_SECURE_COOKIES") == "1"


@app.before_request
def check_csrf():
    """Every request that changes data must carry a valid CSRF token."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        verify_csrf()


@app.before_request
def load_current_user():
    """Look up the logged-in member (if any) once per request and keep them in g.user."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        rows = db.execute("SELECT id, username, display_name, bio, created_at FROM users WHERE id = ?", user_id)
        if rows:
            g.user = rows[0]
        else:
            session.clear()  # the account no longer exists, so drop the stale login


@app.context_processor
def inject_template_helpers():
    """Make csrf_token() and current_user available in every template."""
    pending_incoming = 0
    if g.get("user"):
        pending_incoming = db.execute(
            "SELECT COUNT(*) AS n FROM swap_requests WHERE receiver_id = ? AND status = 'pending'", g.user["id"])[0]["n"]
    return {"csrf_token": csrf_token, "current_user": g.get("user"), "pending_incoming": pending_incoming}


@app.template_filter("when")
def format_when(value):
    """Show a stored session time like 2026-11-03 15:30 as 'Tue 03 Nov 2026, 15:30'."""
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M").strftime("%a %d %b %Y, %H:%M")
    except (TypeError, ValueError):
        return value


@app.after_request
def add_headers(response):
    """Stop browsers caching pages (so Back never shows stale private data) and add basic security headers."""
    if not request.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    # The browser may only load scripts, styles, and fonts from this site and the three CDNs the pages use.
    # Nothing on our pages needs inline scripts or inline style attributes, so both stay blocked.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self' https://cdn.jsdelivr.net; "
        "style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
        "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'self'")
    return response


@app.errorhandler(HTTPException)
def handle_http_error(error):
    """Show a friendly error page instead of a stack trace."""
    messages = {
        400: error.description,
        403: "You don't have permission to do that.",
        404: "We couldn't find that page. Check the address or head back to the home page.",
        405: "That action isn't available here.",
        413: "That request was too large. Shorten what you typed and try again.",
        500: "Something went wrong on our side. Please try again in a moment.",
    }
    message = messages.get(error.code, error.description)
    return render_template("error.html", code=error.code, message=message), error.code


# A real password hash to compare against when the username doesn't exist,
# so a wrong username takes about as long as a wrong password.
DUMMY_HASH = generate_password_hash("placeholder-password")

SKILL_TYPE_LABELS = {"teach": "skills you can teach", "learn": "skills you want to learn"}


@app.route("/")
def index():
    """Landing page for visitors. Members go straight to their dashboard."""
    if g.user:
        return redirect(url_for("dashboard"))
    skill_count = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
    return render_template("index.html", skill_count=skill_count)


@app.route("/register", methods=["GET", "POST"])
def register():
    """Create an account, then log the new member in."""
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "GET":
        return render_template("register.html", errors={}, form={})

    username = request.form.get("username", "").strip()
    typed_display_name = request.form.get("display_name", "").strip()
    display_name = typed_display_name or username  # display name defaults to the username
    password = request.form.get("password", "")
    confirmation = request.form.get("confirmation", "")

    errors = validate_registration(username, display_name, password, confirmation)
    if "username" not in errors and db.execute("SELECT 1 FROM users WHERE username = ?", username):
        errors["username"] = "That username is taken. Try another."

    if not errors:
        try:
            user_id = db.execute(
                "INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)",
                username, display_name, generate_password_hash(password))
        except ValueError:
            # Two people registering the same name at the same moment: the UNIQUE constraint catches it
            errors["username"] = "That username is taken. Try another."

    if errors:
        form = {"username": username, "display_name": typed_display_name}  # never send passwords back
        return render_template("register.html", errors=errors, form=form), 400

    session.clear()  # start a fresh session (and a fresh CSRF token) at login
    session["user_id"] = user_id
    flash(f"Welcome to SkillSwap, {display_name}. Add the skills you can teach and want to learn to get started.", "success")
    return redirect(url_for("dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log a member in. Wrong username and wrong password give the same message."""
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "GET":
        return render_template("login.html", error=None, username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    rows = db.execute("SELECT id, display_name, password_hash FROM users WHERE username = ?", username)
    user = rows[0] if rows else None
    password_ok = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)

    if not user or not password_ok:
        return render_template("login.html", error="Incorrect username or password.", username=username), 401

    session.clear()  # new session and new CSRF token, so an old pre-login session can't be reused
    session["user_id"] = user["id"]
    flash(f"Welcome back, {user['display_name']}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/logout", methods=["POST"])
def logout():
    """Log out. This is a POST (with CSRF token) so another site can't log you out with a link."""
    session.clear()
    flash("You've been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/profile")
@login_required
def profile():
    """The logged-in member's own profile, with skill management."""
    entries = db.execute(
        "SELECT user_skills.id, skills.name, skills.category, user_skills.skill_type "
        "FROM user_skills JOIN skills ON skills.id = user_skills.skill_id "
        "WHERE user_skills.user_id = ? ORDER BY skills.name", g.user["id"])
    # Only offer skills the member hasn't already listed
    available = db.execute(
        "SELECT id, name, category FROM skills "
        "WHERE id NOT IN (SELECT skill_id FROM user_skills WHERE user_id = ?) "
        "ORDER BY category, name", g.user["id"])
    return render_template(
        "profile.html",
        teach=[e for e in entries if e["skill_type"] == "teach"],
        learn=[e for e in entries if e["skill_type"] == "learn"],
        available=available, reviews=get_reviews(g.user["id"]))


@app.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    """Change your own display name and bio."""
    if request.method == "GET":
        return render_template("edit_profile.html", errors={}, form=g.user)

    display_name = request.form.get("display_name", "").strip()
    bio = request.form.get("bio", "").strip()
    errors = validate_profile(display_name, bio)
    if errors:
        return render_template("edit_profile.html", errors=errors, form={"display_name": display_name, "bio": bio}), 400

    # g.user["id"] comes from the session, never from the form, so you can only edit yourself
    db.execute("UPDATE users SET display_name = ?, bio = ? WHERE id = ?", display_name, bio, g.user["id"])
    flash("Profile saved.", "success")
    return redirect(url_for("profile"))


@app.route("/profile/skills", methods=["POST"])
@login_required
def add_skill():
    """Add a catalogue skill to your profile as 'teach' or 'learn'."""
    skill_type = request.form.get("skill_type", "")
    try:
        skill_id = int(request.form.get("skill_id", ""))
    except ValueError:
        skill_id = None
    skill = db.execute("SELECT id, name FROM skills WHERE id = ?", skill_id) if skill_id is not None else []

    if skill_type not in SKILL_TYPE_LABELS or not skill:
        flash("Choose a skill, and say whether you can teach it or want to learn it.", "error")
        return redirect(url_for("profile"))

    try:
        db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, ?)",
                   g.user["id"], skill_id, skill_type)
    except ValueError:  # UNIQUE (user_id, skill_id): it is already on the profile
        flash(f"{skill[0]['name']} is already on your profile.", "info")
    else:
        flash(f"Added {skill[0]['name']} to your {SKILL_TYPE_LABELS[skill_type]}.", "success")
    return redirect(url_for("profile"))


def get_own_skill_entry(entry_id):
    """Fetch one of the logged-in member's skill entries, or 404.

    Filtering on user_id means someone else's entry looks exactly like one that doesn't exist.
    """
    rows = db.execute("SELECT id, skill_type FROM user_skills WHERE id = ? AND user_id = ?", entry_id, g.user["id"])
    if not rows:
        abort(404)
    return rows[0]


@app.route("/profile/skills/<int:entry_id>/switch", methods=["POST"])
@login_required
def switch_skill(entry_id):
    """Move a skill between 'teach' and 'learn'."""
    entry = get_own_skill_entry(entry_id)
    new_type = "learn" if entry["skill_type"] == "teach" else "teach"
    db.execute("UPDATE user_skills SET skill_type = ? WHERE id = ? AND user_id = ?", new_type, entry_id, g.user["id"])
    flash(f"Moved to your {SKILL_TYPE_LABELS[new_type]}.", "success")
    return redirect(url_for("profile"))


@app.route("/profile/skills/<int:entry_id>/remove", methods=["POST"])
@login_required
def remove_skill(entry_id):
    """Remove a skill from your profile."""
    get_own_skill_entry(entry_id)
    db.execute("DELETE FROM user_skills WHERE id = ? AND user_id = ?", entry_id, g.user["id"])
    flash("Skill removed.", "success")
    return redirect(url_for("profile"))


# ---------------------------------------------------------------------------
# Discovery and matching (Phase 4)
# ---------------------------------------------------------------------------

def teach_skill_names(user_ids):
    """Map each member id to the names of the skills they teach (one query for all of them)."""
    if not user_ids:
        return {}
    rows = db.execute(
        "SELECT user_skills.user_id, skills.name FROM user_skills JOIN skills ON skills.id = user_skills.skill_id "
        "WHERE user_skills.skill_type = 'teach' AND user_skills.user_id IN (?) ORDER BY skills.name", user_ids)
    names = {}
    for row in rows:
        names.setdefault(row["user_id"], []).append(row["name"])
    return names


@app.route("/explore")
@login_required
def explore():
    """Browse and search the skills catalogue. Counts only include other members."""
    query = request.args.get("q", "").strip()[:50]
    categories = [row["category"] for row in db.execute("SELECT DISTINCT category FROM skills ORDER BY category")]
    category = request.args.get("category", "").strip()
    if category not in categories:
        category = ""  # ignore anything that isn't a real category

    sql = ("SELECT skills.id, skills.name, skills.category, "
           "(SELECT COUNT(*) FROM user_skills WHERE skill_id = skills.id AND skill_type = 'teach' AND user_id != ?) AS teachers, "
           "(SELECT COUNT(*) FROM user_skills WHERE skill_id = skills.id AND skill_type = 'learn' AND user_id != ?) AS learners "
           "FROM skills")
    params = [g.user["id"], g.user["id"]]
    conditions = []
    if query:
        conditions.append("skills.name LIKE ? ESCAPE '!'")
        params.append("%" + escape_like(query) + "%")
    if category:
        conditions.append("skills.category = ?")
        params.append(category)
    if conditions:  # only fixed SQL text is added here: the user's text always travels as a ? parameter
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY skills.category, skills.name"

    skills = db.execute(sql, *params)
    return render_template("explore.html", skills=skills, categories=categories, query=query, category=category)


@app.route("/skills/<int:skill_id>")
@login_required
def skill_detail(skill_id):
    """One skill, with the other members who can teach it."""
    rows = db.execute("SELECT id, name, category FROM skills WHERE id = ?", skill_id)
    if not rows:
        abort(404)
    skill = rows[0]

    teachers = db.execute(
        "SELECT users.id, users.username, users.display_name, users.bio FROM user_skills "
        "JOIN users ON users.id = user_skills.user_id "
        "WHERE user_skills.skill_id = ? AND user_skills.skill_type = 'teach' AND users.id != ? "
        "ORDER BY LOWER(users.display_name), users.id LIMIT 50", skill_id, g.user["id"])

    learner_count = db.execute(
        "SELECT COUNT(*) AS n FROM user_skills WHERE skill_id = ? AND skill_type = 'learn' AND user_id != ?",
        skill_id, g.user["id"])[0]["n"]

    # Add each teacher's other skills, and say if they would also want something you teach
    their_skills = teach_skill_names([t["id"] for t in teachers])
    matches = find_matches(db, g.user["id"])["by_id"]
    for teacher in teachers:
        teacher["teach_skills"] = their_skills.get(teacher["id"], [])
        match = matches.get(teacher["id"])
        teacher["teaches_you"] = match["teaches_you"] if match else []
        teacher["wants_from_you"] = match["wants_from_you"] if match else []

    i_teach_it = bool(db.execute("SELECT 1 FROM user_skills WHERE user_id = ? AND skill_id = ? AND skill_type = 'teach'",
                                 g.user["id"], skill_id))
    return render_template("skill_detail.html", skill=skill, teachers=teachers, learner_count=learner_count,
                           i_teach_it=i_teach_it)


@app.route("/members/<int:user_id>")
@login_required
def member_profile(user_id):
    """Another member's public profile: name, bio, skills, and how your skills fit together."""
    if user_id == g.user["id"]:
        return redirect(url_for("profile"))
    # Only public fields are selected. The password hash is never read here.
    rows = db.execute("SELECT id, username, display_name, bio, created_at FROM users WHERE id = ?", user_id)
    if not rows:
        abort(404)
    member = rows[0]
    entries = db.execute(
        "SELECT skills.name, skills.category, user_skills.skill_type FROM user_skills "
        "JOIN skills ON skills.id = user_skills.skill_id WHERE user_skills.user_id = ? ORDER BY skills.name", user_id)
    match = find_matches(db, g.user["id"])["by_id"].get(user_id)
    teach = [e for e in entries if e["skill_type"] == "teach"]

    # Is there already a live swap between the two of you? If not, can you send one?
    active = db.execute(
        "SELECT id, status FROM swap_requests WHERE status IN ('pending', 'accepted') AND "
        "((sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?)) ORDER BY id DESC LIMIT 1",
        g.user["id"], user_id, user_id, g.user["id"])
    my_teach_count = db.execute("SELECT COUNT(*) AS n FROM user_skills WHERE user_id = ? AND skill_type = 'teach'",
                                g.user["id"])[0]["n"]
    return render_template(
        "member_profile.html", member=member, match=match, teach=teach,
        learn=[e for e in entries if e["skill_type"] == "learn"],
        reviews=get_reviews(user_id), active_swap=active[0] if active else None, my_teach_count=my_teach_count)


MATCHES_PER_SECTION = 24


@app.route("/matches")
@login_required
def matches():
    """Members whose skills complement yours, best fits first."""
    found = find_matches(db, g.user["id"])
    totals = {key: len(found[key]) for key in ("mutual", "teaches_you_only", "wants_from_you_only")}
    for key in totals:  # very long lists are cut to the best 24, and the page says so
        found[key] = found[key][:MATCHES_PER_SECTION]
    my_counts = db.execute(
        "SELECT skill_type, COUNT(*) AS n FROM user_skills WHERE user_id = ? GROUP BY skill_type", g.user["id"])
    counts = {row["skill_type"]: row["n"] for row in my_counts}
    return render_template("matches.html", found=found, totals=totals,
                           teach_count=counts.get("teach", 0), learn_count=counts.get("learn", 0))


# ---------------------------------------------------------------------------
# Swap requests, sessions, reviews, dashboard (Phase 5)
# ---------------------------------------------------------------------------

# Every query that needs a swap joins the same four tables, so the SQL lives in one place.
SWAP_SELECT = (
    "SELECT swap_requests.id, swap_requests.sender_id, swap_requests.receiver_id, swap_requests.status, "
    "swap_requests.message, swap_requests.created_at, offered.name AS offered_name, requested.name AS requested_name, "
    "sender.display_name AS sender_name, sender.username AS sender_username, "
    "receiver.display_name AS receiver_name, receiver.username AS receiver_username "
    "FROM swap_requests "
    "JOIN skills AS offered ON offered.id = swap_requests.offered_skill_id "
    "JOIN skills AS requested ON requested.id = swap_requests.requested_skill_id "
    "JOIN users AS sender ON sender.id = swap_requests.sender_id "
    "JOIN users AS receiver ON receiver.id = swap_requests.receiver_id ")

SESSION_SELECT = (
    "SELECT learning_sessions.id, learning_sessions.request_id, learning_sessions.scheduled_at, learning_sessions.topic, "
    "learning_sessions.status, learning_sessions.confirmed_by_sender, learning_sessions.confirmed_by_receiver, "
    "swap_requests.sender_id, swap_requests.receiver_id, swap_requests.status AS swap_status, "
    "offered.name AS offered_name, requested.name AS requested_name, "
    "sender.display_name AS sender_name, receiver.display_name AS receiver_name "
    "FROM learning_sessions "
    "JOIN swap_requests ON swap_requests.id = learning_sessions.request_id "
    "JOIN skills AS offered ON offered.id = swap_requests.offered_skill_id "
    "JOIN skills AS requested ON requested.id = swap_requests.requested_skill_id "
    "JOIN users AS sender ON sender.id = swap_requests.sender_id "
    "JOIN users AS receiver ON receiver.id = swap_requests.receiver_id ")


def describe_swap(swap):
    """Add 'my point of view' fields: my role, who the other person is, which skill I teach and which I learn."""
    is_sender = swap["sender_id"] == g.user["id"]
    swap["role"] = "sender" if is_sender else "receiver"
    other = "receiver" if is_sender else "sender"
    swap["other_id"] = swap[other + "_id"]
    swap["other_name"] = swap[other + "_name"]
    swap["other_username"] = swap[other + "_username"]
    swap["teach_name"] = swap["offered_name"] if is_sender else swap["requested_name"]
    swap["learn_name"] = swap["requested_name"] if is_sender else swap["offered_name"]
    return swap


def get_my_swap(request_id):
    """Fetch a swap that the logged-in member is part of, or 404.

    Anyone who is neither the sender nor the receiver gets a 404, exactly as if it didn't exist.
    """
    rows = db.execute(SWAP_SELECT + "WHERE swap_requests.id = ? AND (swap_requests.sender_id = ? OR swap_requests.receiver_id = ?)",
                      request_id, g.user["id"], g.user["id"])
    if not rows:
        abort(404)
    return describe_swap(rows[0])


def describe_session(row):
    """Add 'my point of view' fields to a session row."""
    is_sender = row["sender_id"] == g.user["id"]
    row["role"] = "sender" if is_sender else "receiver"
    row["my_confirmed"] = bool(row["confirmed_by_sender"] if is_sender else row["confirmed_by_receiver"])
    row["their_confirmed"] = bool(row["confirmed_by_receiver"] if is_sender else row["confirmed_by_sender"])
    row["other_name"] = row["receiver_name"] if is_sender else row["sender_name"]
    row["teach_name"] = row["offered_name"] if is_sender else row["requested_name"]
    row["learn_name"] = row["requested_name"] if is_sender else row["offered_name"]
    return row


def get_my_session(session_id):
    """Fetch a session that belongs to one of the logged-in member's swaps, or 404."""
    rows = db.execute(SESSION_SELECT + "WHERE learning_sessions.id = ? AND (swap_requests.sender_id = ? OR swap_requests.receiver_id = ?)",
                      session_id, g.user["id"], g.user["id"])
    if not rows:
        abort(404)
    return describe_session(rows[0])


def get_reviews(user_id):
    """Reviews a member has received, newest first, with their average rating."""
    summary = db.execute("SELECT COUNT(*) AS n, AVG(rating) AS average FROM reviews WHERE reviewee_id = ?", user_id)[0]
    rows = db.execute(
        "SELECT reviews.rating, reviews.comment, reviews.created_at, users.display_name AS reviewer_name, "
        "users.id AS reviewer_id, offered.name AS offered_name, requested.name AS requested_name "
        "FROM reviews JOIN users ON users.id = reviews.reviewer_id "
        "JOIN swap_requests ON swap_requests.id = reviews.request_id "
        "JOIN skills AS offered ON offered.id = swap_requests.offered_skill_id "
        "JOIN skills AS requested ON requested.id = swap_requests.requested_skill_id "
        "WHERE reviews.reviewee_id = ? ORDER BY reviews.created_at DESC, reviews.id DESC LIMIT 20", user_id)
    average = round(summary["average"], 1) if summary["average"] is not None else None
    return {"count": summary["n"], "average": average, "rows": rows}


def teach_options(user_id):
    """The skills a member teaches, as (id, name) rows."""
    return db.execute(
        "SELECT skills.id, skills.name FROM user_skills JOIN skills ON skills.id = user_skills.skill_id "
        "WHERE user_skills.user_id = ? AND user_skills.skill_type = 'teach' ORDER BY skills.name", user_id)


def to_int(text):
    """Turn form text into an int, or None if it isn't one."""
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


# ---- dashboard -------------------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    """Home page for members: skills summary, best matches, pending requests, and upcoming sessions."""
    me = g.user["id"]
    counts = {row["skill_type"]: row["n"] for row in db.execute(
        "SELECT skill_type, COUNT(*) AS n FROM user_skills WHERE user_id = ? GROUP BY skill_type", me)}

    found = find_matches(db, me)
    top_matches = (found["mutual"] + found["teaches_you_only"] + found["wants_from_you_only"])[:3]
    match_total = len(found["by_id"])

    incoming = [describe_swap(r) for r in db.execute(
        SWAP_SELECT + "WHERE swap_requests.receiver_id = ? AND swap_requests.status = 'pending' "
        "ORDER BY swap_requests.id DESC LIMIT 3", me)]
    outgoing_pending = db.execute(
        "SELECT COUNT(*) AS n FROM swap_requests WHERE sender_id = ? AND status = 'pending'", me)[0]["n"]
    incoming_total = db.execute(
        "SELECT COUNT(*) AS n FROM swap_requests WHERE receiver_id = ? AND status = 'pending'", me)[0]["n"]

    upcoming = [describe_session(r) for r in db.execute(
        SESSION_SELECT + "WHERE (swap_requests.sender_id = ? OR swap_requests.receiver_id = ?) "
        "AND learning_sessions.status = 'scheduled' AND swap_requests.status = 'accepted' "
        "ORDER BY learning_sessions.scheduled_at, learning_sessions.id LIMIT 3", me, me)]

    return render_template(
        "dashboard.html", teach_count=counts.get("teach", 0), learn_count=counts.get("learn", 0),
        top_matches=top_matches, match_total=match_total, incoming=incoming, incoming_total=incoming_total,
        outgoing_pending=outgoing_pending, upcoming=upcoming, reviews=get_reviews(me))


# ---- swap requests -----------------------------------------------------------

@app.route("/members/<int:user_id>/request", methods=["GET", "POST"])
@login_required
def new_request(user_id):
    """Send a swap request: offer one skill you teach, ask for one they teach."""
    me = g.user["id"]
    if user_id == me:
        flash("You can't send a swap request to yourself.", "error")
        return redirect(url_for("profile"))
    rows = db.execute("SELECT id, username, display_name FROM users WHERE id = ?", user_id)
    if not rows:
        abort(404)
    member = rows[0]
    my_teach, their_teach = teach_options(me), teach_options(user_id)

    errors, form = {}, {}
    if request.method == "POST":
        offered_id = to_int(request.form.get("offered_skill_id"))
        requested_id = to_int(request.form.get("requested_skill_id"))
        message = request.form.get("message", "").strip()
        form = {"offered": offered_id, "requested": requested_id, "message": message}
        errors = validate_swap_message(message)

        # The skills must really be on the right profiles: I must teach what I offer, they must teach what I ask for
        if offered_id not in [s["id"] for s in my_teach]:
            errors["offered_skill_id"] = "Choose a skill that you teach."
        if requested_id not in [s["id"] for s in their_teach]:
            errors["requested_skill_id"] = f"Choose a skill that {member['display_name']} teaches."
        if not errors and offered_id == requested_id:
            errors["requested_skill_id"] = "Choose two different skills."
        if not errors and db.execute(
                "SELECT 1 FROM swap_requests WHERE sender_id = ? AND receiver_id = ? AND offered_skill_id = ? "
                "AND requested_skill_id = ? AND status IN ('pending', 'accepted')", me, user_id, offered_id, requested_id):
            errors["requested_skill_id"] = "You already have a pending or accepted request for this exact swap."

        if not errors:
            try:
                request_id = db.execute(
                    "INSERT INTO swap_requests (sender_id, receiver_id, offered_skill_id, requested_skill_id, message) "
                    "VALUES (?, ?, ?, ?, ?)", me, user_id, offered_id, requested_id, message)
            except ValueError:  # the unique index caught a double-click that raced past the check above
                errors["requested_skill_id"] = "You already have a pending or accepted request for this exact swap."
            else:
                flash(f"Swap request sent to {member['display_name']}.", "success")
                return redirect(url_for("request_detail", request_id=request_id))
    else:
        # Pre-select the skills that make this a good match
        match = find_matches(db, me)["by_id"].get(user_id)
        wanted_from_me = match["wants_from_you"] if match else []
        taught_to_me = match["teaches_you"] if match else []
        form = {
            "offered": next((s["id"] for s in my_teach if s["name"] in wanted_from_me), my_teach[0]["id"] if my_teach else None),
            "requested": next((s["id"] for s in their_teach if s["name"] in taught_to_me), their_teach[0]["id"] if their_teach else None),
            "message": ""}

    return render_template("new_request.html", member=member, my_teach=my_teach, their_teach=their_teach,
                           errors=errors, form=form), (400 if errors else 200)


@app.route("/requests")
@login_required
def requests_list():
    """Incoming and outgoing swap requests, pending ones first."""
    me = g.user["id"]
    rows = db.execute(
        SWAP_SELECT + "WHERE swap_requests.sender_id = ? OR swap_requests.receiver_id = ? "
        "ORDER BY CASE swap_requests.status WHEN 'pending' THEN 0 WHEN 'accepted' THEN 1 ELSE 2 END, swap_requests.id DESC",
        me, me)
    swaps = [describe_swap(r) for r in rows]
    return render_template("requests.html",
                           incoming=[s for s in swaps if s["role"] == "receiver"],
                           outgoing=[s for s in swaps if s["role"] == "sender"])


def show_request(request_id, errors=None, form=None, status=200):
    """Render one swap with its sessions and review options. Used by the page and by form errors."""
    swap = get_my_swap(request_id)
    sessions = [describe_session(r) for r in db.execute(
        SESSION_SELECT + "WHERE learning_sessions.request_id = ? ORDER BY learning_sessions.scheduled_at, learning_sessions.id",
        request_id)]
    has_completed = any(s["status"] == "completed" for s in sessions)
    reviewed = bool(db.execute("SELECT 1 FROM reviews WHERE reviewer_id = ? AND request_id = ?", g.user["id"], request_id))
    return render_template(
        "request_detail.html", swap=swap, sessions=sessions, has_completed=has_completed, reviewed=reviewed,
        earliest=datetime.now().strftime("%Y-%m-%dT%H:%M"), errors=errors or {}, form=form or {}), status


@app.route("/requests/<int:request_id>")
@login_required
def request_detail(request_id):
    return show_request(request_id)


@app.route("/requests/<int:request_id>/<action>", methods=["POST"])
@login_required
def change_request(request_id, action):
    """Accept, decline, or cancel a request. Who may do what, and from which status, is decided by check_request_action."""
    if action not in ("accept", "decline", "cancel"):
        abort(404)
    swap = get_my_swap(request_id)
    problem = check_request_action(action, swap["status"], swap["role"])
    if problem:
        code, message = problem
        if code == 403:
            abort(403)
        flash(message, "error")
        return redirect(url_for("request_detail", request_id=request_id))

    if action == "cancel" and swap["status"] == "accepted" and db.execute(
            "SELECT 1 FROM learning_sessions WHERE request_id = ? AND status = 'completed'", request_id):
        flash("A session in this swap has already been completed, so it can't be cancelled.", "error")
        return redirect(url_for("request_detail", request_id=request_id))

    new_status = {"accept": "accepted", "decline": "declined", "cancel": "cancelled"}[action]
    # "AND status = ?" makes this safe if two people click at once: only the first change succeeds
    changed = db.execute("UPDATE swap_requests SET status = ? WHERE id = ? AND status = ?",
                         new_status, request_id, swap["status"])
    if not changed:
        flash("This request was just changed by someone else. Check its current status below.", "warning")
        return redirect(url_for("request_detail", request_id=request_id))

    if action == "cancel":  # cancelling a swap also cancels sessions that haven't happened yet
        db.execute("UPDATE learning_sessions SET status = 'cancelled' WHERE request_id = ? AND status = 'scheduled'", request_id)

    flash({"accept": f"You accepted the swap with {swap['other_name']}. You can now schedule sessions.",
           "decline": "You declined the request.",
           "cancel": "The swap was cancelled."}[action], "success")
    return redirect(url_for("request_detail", request_id=request_id))


# ---- sessions -----------------------------------------------------------------

@app.route("/requests/<int:request_id>/sessions", methods=["POST"])
@login_required
def create_session(request_id):
    """Schedule a learning session. Only accepted swaps can have sessions."""
    swap = get_my_swap(request_id)
    if swap["status"] != "accepted":
        flash("Sessions can only be scheduled for swaps that have been accepted.", "error")
        return redirect(url_for("request_detail", request_id=request_id))

    topic = request.form.get("topic", "").strip()
    when_text = request.form.get("scheduled_at", "").strip()
    scheduled_at, errors = validate_session_form(topic, when_text)
    if errors:
        return show_request(request_id, errors=errors, form={"topic": topic, "scheduled_at": when_text}, status=400)

    if db.execute("SELECT 1 FROM learning_sessions WHERE request_id = ? AND scheduled_at = ? AND topic = ? AND status = 'scheduled'",
                  request_id, scheduled_at, topic):
        return show_request(request_id, errors={"topic": "You already scheduled a session with this topic at this time."},
                            form={"topic": topic, "scheduled_at": when_text}, status=400)
    db.execute("INSERT INTO learning_sessions (request_id, scheduled_at, topic) VALUES (?, ?, ?)",
               request_id, scheduled_at, topic)
    flash("Session scheduled.", "success")
    return redirect(url_for("request_detail", request_id=request_id))


@app.route("/sessions")
@login_required
def sessions_list():
    """All your sessions, split into scheduled, completed, and cancelled."""
    rows = [describe_session(r) for r in db.execute(
        SESSION_SELECT + "WHERE swap_requests.sender_id = ? OR swap_requests.receiver_id = ? "
        "ORDER BY learning_sessions.scheduled_at, learning_sessions.id", g.user["id"], g.user["id"])]
    return render_template(
        "sessions.html",
        scheduled=[s for s in rows if s["status"] == "scheduled"],
        completed=[s for s in reversed(rows) if s["status"] == "completed"],
        cancelled=[s for s in reversed(rows) if s["status"] == "cancelled"])


def back_to_page(session_row):
    """After a session action, return to the page the button was on (a fixed list, so no open redirects)."""
    if request.form.get("from") == "request":
        return redirect(url_for("request_detail", request_id=session_row["request_id"]))
    return redirect(url_for("sessions_list"))


@app.route("/sessions/<int:session_id>/confirm", methods=["POST"])
@login_required
def confirm_session(session_id):
    """Record that YOU say the session happened. It becomes 'completed' only when both people have confirmed."""
    session_row = get_my_session(session_id)
    if session_row["status"] != "scheduled" or session_row["swap_status"] != "accepted":
        flash("This session can no longer be confirmed.", "error")
        return back_to_page(session_row)
    if session_row["my_confirmed"]:
        flash("You've already confirmed this session.", "info")
        return back_to_page(session_row)

    # The column name below comes from this fixed choice, never from the request
    column = "confirmed_by_sender" if session_row["role"] == "sender" else "confirmed_by_receiver"
    db.execute(f"UPDATE learning_sessions SET {column} = 1 WHERE id = ? AND status = 'scheduled'", session_id)
    # Complete it only if BOTH flags are now set (the database also refuses a completed session without both)
    done = db.execute("UPDATE learning_sessions SET status = 'completed' WHERE id = ? AND status = 'scheduled' "
                      "AND confirmed_by_sender = 1 AND confirmed_by_receiver = 1", session_id)
    if done:
        flash("Session complete. You can now review this swap from the request page.", "success")
    else:
        flash(f"You confirmed. Waiting for {session_row['other_name']} to confirm too.", "success")
    return back_to_page(session_row)


@app.route("/sessions/<int:session_id>/cancel", methods=["POST"])
@login_required
def cancel_session(session_id):
    """Either person can cancel a session that hasn't been completed."""
    session_row = get_my_session(session_id)
    changed = db.execute("UPDATE learning_sessions SET status = 'cancelled' WHERE id = ? AND status = 'scheduled'", session_id)
    if changed:
        flash("Session cancelled.", "success")
    else:
        flash("Only a scheduled session can be cancelled.", "error")
    return back_to_page(session_row)


# ---- reviews ---------------------------------------------------------------------

def review_problem(swap):
    """Why this member can't review this swap right now, or None if they can."""
    if swap["status"] != "accepted":
        return "You can only review a swap that was accepted."
    if not db.execute("SELECT 1 FROM learning_sessions WHERE request_id = ? AND status = 'completed'", swap["id"]):
        return "You can review once at least one session has been completed by both of you."
    if db.execute("SELECT 1 FROM reviews WHERE reviewer_id = ? AND request_id = ?", g.user["id"], swap["id"]):
        return "You've already reviewed this swap."
    return None


@app.route("/requests/<int:request_id>/review", methods=["GET", "POST"])
@login_required
def review_swap(request_id):
    """Review the other person after a completed exchange. One review per person per swap."""
    swap = get_my_swap(request_id)
    problem = review_problem(swap)
    if problem:
        flash(problem, "error")
        return redirect(url_for("request_detail", request_id=request_id))
    if request.method == "GET":
        return render_template("review.html", swap=swap, errors={}, form={})

    rating_text = request.form.get("rating", "")
    comment = request.form.get("comment", "").strip()
    rating, errors = validate_review_form(rating_text, comment)
    if errors:
        return render_template("review.html", swap=swap, errors=errors, form={"rating": rating_text, "comment": comment}), 400
    try:
        # The person being reviewed comes from the swap, never from the form
        db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating, comment) VALUES (?, ?, ?, ?, ?)",
                   g.user["id"], swap["other_id"], request_id, rating, comment)
    except ValueError:  # UNIQUE (reviewer_id, request_id): a second submit is refused by the database
        flash("You've already reviewed this swap.", "error")
        return redirect(url_for("request_detail", request_id=request_id))
    flash(f"Thanks. Your review of {swap['other_name']} was saved.", "success")
    return redirect(url_for("request_detail", request_id=request_id))
