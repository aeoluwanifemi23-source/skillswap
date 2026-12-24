-- AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
-- SkillSwap database schema for PostgreSQL (used by the hosted site).
-- schema.sql is the SQLite version. Any change to one must be made to the other.
-- Applied by init_db.py, one statement at a time.
-- Rule for this file: comments never contain a semicolon.
-- Every statement uses IF NOT EXISTS, so running it twice is safe.
-- Foreign keys are always enforced by PostgreSQL, so a row can never point at a missing parent.

-- CITEXT is text that ignores capitalisation, like COLLATE NOCASE in SQLite.
CREATE EXTENSION IF NOT EXISTS citext;

-- Dates are stored as text in the same format as SQLite, so the pages show them the same way.

-- Accounts and profile data. Usernames are unique regardless of capitalisation.
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      CITEXT NOT NULL UNIQUE
                  CHECK (length(username) BETWEEN 3 AND 30),
    display_name  TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 50),
    password_hash TEXT NOT NULL,
    bio           TEXT NOT NULL DEFAULT '' CHECK (length(bio) <= 500),
    created_at    TEXT NOT NULL DEFAULT to_char(now() AT TIME ZONE 'utc', 'YYYY-MM-DD HH24:MI:SS')
);

-- The shared catalogue: each skill is stored once and reused by everyone.
CREATE TABLE IF NOT EXISTS skills (
    id       SERIAL PRIMARY KEY,
    name     CITEXT NOT NULL UNIQUE,
    category TEXT NOT NULL
);

-- Links a member to a skill they teach or want to learn.
-- UNIQUE (user_id, skill_id) means one relationship per skill: you cannot both teach and learn Python.
CREATE TABLE IF NOT EXISTS user_skills (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    skill_id   INTEGER NOT NULL REFERENCES skills(id),
    skill_type TEXT NOT NULL CHECK (skill_type IN ('teach', 'learn')),
    UNIQUE (user_id, skill_id)
);

-- Speeds up "who teaches skill X" lookups used by Explore and Matches.
CREATE INDEX IF NOT EXISTS idx_user_skills_skill ON user_skills (skill_id, skill_type);

-- A request from one member to another. The sender offers to teach one skill
-- and asks the receiver to teach a different one.
CREATE TABLE IF NOT EXISTS swap_requests (
    id                 SERIAL PRIMARY KEY,
    sender_id          INTEGER NOT NULL REFERENCES users(id),
    receiver_id        INTEGER NOT NULL REFERENCES users(id),
    offered_skill_id   INTEGER NOT NULL REFERENCES skills(id),
    requested_skill_id INTEGER NOT NULL REFERENCES skills(id),
    status             TEXT NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'accepted', 'declined', 'cancelled')),
    message            TEXT NOT NULL DEFAULT '' CHECK (length(message) <= 500),
    created_at         TEXT NOT NULL DEFAULT to_char(now() AT TIME ZONE 'utc', 'YYYY-MM-DD HH24:MI:SS'),
    CHECK (sender_id != receiver_id),
    CHECK (offered_skill_id != requested_skill_id)
);

-- Fast lookups for the Requests page (incoming and outgoing, filtered by status).
CREATE INDEX IF NOT EXISTS idx_swap_requests_receiver ON swap_requests (receiver_id, status);
CREATE INDEX IF NOT EXISTS idx_swap_requests_sender   ON swap_requests (sender_id, status);

-- Stops the same person sending the same pending request twice.
CREATE UNIQUE INDEX IF NOT EXISTS idx_swap_requests_one_pending
    ON swap_requests (sender_id, receiver_id, offered_skill_id, requested_skill_id)
    WHERE status = 'pending';

-- A learning session inside an accepted swap request.
-- Flask checks that the request is accepted before a session is created.
-- The CHECK at the bottom is a second safety net: a session can only be
-- marked completed once both people have confirmed.
CREATE TABLE IF NOT EXISTS learning_sessions (
    id                    SERIAL PRIMARY KEY,
    request_id            INTEGER NOT NULL REFERENCES swap_requests(id),
    scheduled_at          TEXT NOT NULL,
    topic                 TEXT NOT NULL CHECK (length(topic) BETWEEN 1 AND 100),
    status                TEXT NOT NULL DEFAULT 'scheduled'
                          CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    confirmed_by_sender   INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_sender IN (0, 1)),
    confirmed_by_receiver INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_receiver IN (0, 1)),
    CHECK (status != 'completed' OR (confirmed_by_sender = 1 AND confirmed_by_receiver = 1))
);

CREATE INDEX IF NOT EXISTS idx_sessions_request ON learning_sessions (request_id);
CREATE INDEX IF NOT EXISTS idx_sessions_upcoming ON learning_sessions (status, scheduled_at);

-- One review per person per exchange. Flask checks eligibility, the database blocks duplicates.
CREATE TABLE IF NOT EXISTS reviews (
    id          SERIAL PRIMARY KEY,
    reviewer_id INTEGER NOT NULL REFERENCES users(id),
    reviewee_id INTEGER NOT NULL REFERENCES users(id),
    request_id  INTEGER NOT NULL REFERENCES swap_requests(id),
    rating      INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment     TEXT NOT NULL DEFAULT '' CHECK (length(comment) <= 500),
    created_at  TEXT NOT NULL DEFAULT to_char(now() AT TIME ZONE 'utc', 'YYYY-MM-DD HH24:MI:SS'),
    UNIQUE (reviewer_id, request_id),
    CHECK (reviewer_id != reviewee_id)
);

-- Profile pages list the reviews a member has received.
CREATE INDEX IF NOT EXISTS idx_reviews_reviewee ON reviews (reviewee_id);
