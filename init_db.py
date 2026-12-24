# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Create (or safely update) the SkillSwap database.

Usage:
    python init_db.py            create skillswap.db if it is missing, then apply schema.sql and seed.sql
    python init_db.py --reset    delete the database first (asks you to confirm)

If DATABASE_URL is set, it sets up that PostgreSQL database instead (this is what the hosted site does).

Running it twice without --reset is safe: the SQL files only create what is missing.
"""
import os
import sys

import sqlparse
from cs50 import SQL

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "skillswap.db")


def run_sql_file(db, filename):
    """Run every statement in a .sql file, one at a time (cs50.SQL runs one statement per call)."""
    with open(os.path.join(BASE_DIR, filename)) as file:
        text = file.read()
    for statement in sqlparse.split(text):
        statement = sqlparse.format(statement, strip_comments=True).strip()
        if statement:
            db.execute(statement)


def connect_postgres(url):
    """Connect to PostgreSQL. pool_pre_ping replaces connections that the host closed while the site was idle."""
    # Hosts write the address as postgres:// or postgresql://. SQLAlchemy also needs the driver's name.
    address = url.split("://", 1)[1]
    return SQL(f"postgresql+psycopg2://{address}", pool_pre_ping=True)


def init_postgres(url):
    """Create any missing tables and skills in a PostgreSQL database. Never deletes anything."""
    db = connect_postgres(url)
    run_sql_file(db, "schema_postgres.sql")
    run_sql_file(db, "seed.sql")
    return db


def init_database(path=DEFAULT_DB, reset=False):
    """Build the database at `path` and return a cs50.SQL connection to it."""
    if reset and os.path.exists(path):
        os.remove(path)
    if not os.path.exists(path):
        open(path, "w").close()  # cs50.SQL needs the file to exist before it connects
    db = SQL(f"sqlite:///{path}")
    run_sql_file(db, "schema.sql")
    run_sql_file(db, "seed.sql")
    return db


if __name__ == "__main__":
    if os.environ.get("DATABASE_URL"):
        if "--reset" in sys.argv:
            sys.exit("--reset only works on the local SQLite database.")
        db = init_postgres(os.environ["DATABASE_URL"])
        print("PostgreSQL ready. Skills in catalogue:", db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"])
        sys.exit()
    reset = "--reset" in sys.argv
    if reset and os.path.exists(DEFAULT_DB):
        answer = input("This permanently deletes skillswap.db and all its data. Type 'yes' to continue: ")
        if answer.strip().lower() != "yes":
            sys.exit("Cancelled. Nothing was changed.")
    db = init_database(reset=reset)
    tables = db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    skills = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
    print(f"Database ready: {DEFAULT_DB}")
    print("Tables:", ", ".join(row["name"] for row in tables))
    print(f"Skills in catalogue: {skills}")
