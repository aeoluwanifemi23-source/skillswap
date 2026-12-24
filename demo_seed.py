# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Build a SEPARATE demo database with a few sample members, for recording the demo video.

Usage:
    python demo_seed.py                 create demo.db (refuses to overwrite an existing one)
    python demo_seed.py --reset         delete demo.db and rebuild it
    SKILLSWAP_DB=demo.db flask run      run the app against the demo data instead of your real data

Your real skillswap.db is never touched. Every demo member uses the password printed below.
"""
import os
import sys

from werkzeug.security import generate_password_hash

from init_db import BASE_DIR, init_database

DEMO_DB = os.path.join(BASE_DIR, "demo.db")
DEMO_PASSWORD = "demo-password-123"

# username, display name, bio, skills they teach, skills they want to learn
MEMBERS = [
    ("ada", "Ada Lovelace", "Second-year student who likes teaching what I just learned.", ["Python", "SQL"], ["Blender", "Figma"]),
    ("tunde", "Tunde Bakare", "I make 3D art and UI mockups, and I'd like to finally learn to code.", ["Blender", "Figma"], ["Python"]),
    ("kemi", "Kemi Adeyemi", "Designer who wants to get better with spreadsheets.", ["Blender"], ["Excel"]),
    ("sam", "Sam Okafor", "Finance student. Excel is my thing, programming is not.", ["Excel"], ["Python", "SQL"]),
]


def seed(path=DEMO_DB, reset=False):
    """Create the demo database at `path` and fill it. Returns the cs50.SQL connection."""
    if os.path.exists(path) and not reset:
        raise SystemExit(f"{os.path.basename(path)} already exists. Run with --reset to rebuild it.")
    db = init_database(path, reset=reset)
    skill_ids = {row["name"]: row["id"] for row in db.execute("SELECT id, name FROM skills")}
    password_hash = generate_password_hash(DEMO_PASSWORD)
    for username, display_name, bio, teach, learn in MEMBERS:
        user_id = db.execute("INSERT INTO users (username, display_name, password_hash, bio) VALUES (?, ?, ?, ?)",
                             username, display_name, password_hash, bio)
        for names, skill_type in ((teach, "teach"), (learn, "learn")):
            for name in names:
                db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, ?)",
                           user_id, skill_ids[name], skill_type)
    return db


if __name__ == "__main__":
    seed(reset="--reset" in sys.argv)
    print(f"Demo database ready: {DEMO_DB}")
    print("Run it with:  SKILLSWAP_DB=demo.db flask run --debug")
    print(f"Log in as any of: {', '.join(m[0] for m in MEMBERS)}   password: {DEMO_PASSWORD}")
