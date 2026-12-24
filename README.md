# SkillSwap
**[Live site](https://skillswap-0w1p.onrender.com)** · **[Watch the demo video](https://youtu.be/kfcBPrH_TxY)** · CS50x 2026 final project · Python, Flask, SQL, Bootstrap 5

The live site runs on a free server, so the first visit after a quiet spell can take about a minute.

SkillSwap is a web application where people trade skills instead of paying for lessons. Every member lists the skills
they can teach and the skills they want to learn. SkillSwap then finds other members whose skills fit in both
directions (for example, one member teaches Python and wants to learn Blender, and another teaches Blender and wants to
learn Python), shows *why* they fit, and walks the two people through a complete exchange: a swap request that the
other person can accept or decline, learning sessions that are only complete when **both** people confirm them, and
reviews that can only be written after a real, completed session.

## What the application does

- **Accounts:** registration with unique usernames (case-insensitive), hashed passwords, login, logout, and pages that
  only logged-in members can see.
- **Profiles:** a display name, a short bio, and two lists of skills (teach and learn) chosen from a shared catalogue of
  41 skills in 9 categories. Skills can be added, moved between the two lists, and removed.
- **Explore:** browse and search the catalogue (case-insensitive, with category filters), open a skill to see who
  teaches it, and open any member's public profile.
- **Matches:** a ranked list built from the database. Members who can teach each other come first ("mutual matches"),
  followed by members who only teach what you want, and members who only want what you teach. Each card names the skills
  behind the match.
- **Swap requests:** offer one skill you teach in return for one the other person teaches. The receiver accepts or
  declines, the sender can withdraw a pending request, and either person can cancel an accepted swap as long as no
  session has been completed.
- **Sessions:** schedule sessions inside an accepted swap. Each person confirms separately, and a session becomes
  *completed* only when both have.
- **Reviews:** a 1 to 5 rating and an optional comment, one per person per swap, shown on the reviewed member's profile
  with an average.
- **Dashboard:** a summary of your skills, your best matches, requests waiting for you, and upcoming sessions.

## How to run it

Python 3.10 or newer is required (it was developed and tested with Python 3.12).

```bash
git clone https://github.com/aeoluwanifemi23-source/skillswap.git
cd skillswap
pip install -r requirements.txt
python init_db.py            # creates skillswap.db and loads the skills catalogue
flask run --debug            # then open the address Flask prints
```

To try the whole workflow quickly, `python demo_seed.py` builds a separate `demo.db` with four sample members, and
`SKILLSWAP_DB=demo.db flask run --debug` runs the app on that data (password for every demo member:
`demo-password-123`). The automated tests run with `python -m unittest discover -s tests -v`, and `TESTING.md` is a
manual checklist.

## Hosting

Locally the app uses a SQLite file. When `DATABASE_URL` is set, it uses PostgreSQL instead, because free hosts wipe local
files on restart. `render.yaml` holds the settings for Render: create a Blueprint from this repository and enter a
PostgreSQL address when it asks for `DATABASE_URL`. The live site uses a free Neon database. Use its direct address, not the
pooled one.

## Files

**Application code**

- `app.py` contains the Flask application: configuration, the database connection, security headers, error pages, and
  all 23 routes (accounts, profiles, Explore, matches, requests, sessions, reviews, dashboard). Each route is short and
  commented, and the rules that decide what is allowed live in `helpers.py`.
- `helpers.py` holds the reusable logic: the CSRF token functions, the `login_required` decorator, input validation,
  `find_matches` (the matching query), `check_request_action` (which status changes are legal and who may make them),
  and the validators for sessions and reviews.
- `init_db.py` creates the database file and runs `schema.sql` and `seed.sql`. It is safe to run twice, and `--reset`
  asks for confirmation before deleting anything.
- `demo_seed.py` builds the optional demo database described above. It never touches the real database.

**Database**

- `schema.sql` defines six tables (`users`, `skills`, `user_skills`, `swap_requests`, `learning_sessions`, `reviews`)
  with foreign keys, `CHECK` constraints, unique constraints, and seven indexes.
- `schema_postgres.sql` is the same design written for PostgreSQL, used on the hosted site.
- `seed.sql` loads the skills catalogue. It deliberately contains no users.

**Pages and styling**

- `templates/` has 22 Jinja templates. `layout.html` is the shared page (navigation, messages, footer), and the files
  that start with an underscore (`_member_card.html`, `_session_macros.html`, `_reviews.html`, and so on) are reusable
  pieces, so a member card or a session card looks and behaves the same everywhere it appears.
- `static/css/styles.css` is the design system: colours as variables (navy, indigo, and teal for success), type, and
  every component. It sits on top of Bootstrap 5.
- `static/js/app.js` holds the small behaviours: "are you sure?" boxes, character counters, messages that fade away, and
  switching a form's buttons off after it is sent so a double-click can't send it twice.
- `static/images/favicon.svg` is the site icon.

**Tests and documents**

- `tests/` contains 176 automated tests across six files. `common.py` builds a throwaway database so the real one is
  never touched.
- `TESTING.md` is the manual checklist, and `ARCHITECTURE.md` explains how everything fits together.

## Design decisions

- **`cs50.SQL` instead of plain `sqlite3`.** It is what the course uses, it takes `?` placeholders so user input is never
  pasted into SQL, and it turns on foreign-key enforcement, which was checked rather than assumed.
- **Rules live in the database and in Python.** Python gives friendly error messages, and the `CHECK`, `UNIQUE` and
  foreign-key rules mean bad data is refused even if a Python check is missed. For example, a session cannot be marked
  completed unless both confirmation columns are set, and a swap cannot offer and request the same skill.
- **A swap request records both skills** (`offered_skill_id`, `requested_skill_id`) instead of only naming two people.
  That makes the request meaningful, lets the server check that you really teach what you offer, and gives sessions and
  reviews their context.
- **A member holds each skill once.** The table has `UNIQUE (user_id, skill_id)`, so you cannot teach and learn the same
  skill. This keeps matching unambiguous.
- **Mutual completion.** Each person has their own confirmation column, so neither can complete a session alone.
- **Status changes are guarded.** Changes use `UPDATE ... WHERE status = ?`, so two quick clicks cannot both succeed,
  and the legal transitions are one function that is tested against every combination.
- **Members who aren't part of a swap get a 404**, as if it did not exist, rather than a 403 that confirms it does.
- **CSRF protection is hand-written** (a token in the signed session cookie, checked on every state-changing request)
  instead of a library, because it is about twenty lines that can be read and explained.
- **Everything else is deliberately plain:** Flask's own signed-cookie sessions, server-rendered templates, and no
  JavaScript framework.

## Security

Passwords are stored only as salted hashes. All SQL uses placeholders. Every form carries a CSRF token. Output is
escaped by Jinja, so text a member types is shown as text and never runs. Logging in starts a fresh session. A strict
content security policy limits where scripts and styles can load from, requests over 64 KB are refused, and invisible
control characters are rejected in text fields. A test reads the app's own list of routes and checks that every route
that changes data rejects a missing or forged token and that every page except the three public ones requires a login.

## Testing

176 automated tests cover validation, the matching logic, every legal and illegal status change, permission checks
(for example, trying to change another member's swap), duplicate submissions, and a full request-to-review journey.
The same tests run on SQLite and PostgreSQL on every push.
The interface was also checked in a real browser (Chromium) at widths from 320 to 1280 pixels, scanned for accessibility
problems with axe-core (no violations remained), and checked for keyboard use: the skip link, tabbing through forms, and
submitting a form with the Enter key.

## Known limitations

There is no password reset, no limit on repeated wrong passwords, and no email. Confirming a session is not tied to its
scheduled time, and times are stored exactly as typed, with no time-zone handling. These were left out to keep the
project understandable.

## Use of AI

This project was built with the help of Claude, Anthropic's AI assistant. CS50's final-project rules allow outside AI
tools as long as the essence of the work is the student's own and the use is cited, so the use is cited here and in a
comment at the top of every source file.

- **What Claude did:** wrote the application code, templates, styling, database schema, tests, and documentation from the
  requirements it was given, and ran the automated tests and browser checks.
- **What I did:** supplied the product requirements; made the design decisions I was asked to make, including using
  `cs50.SQL`, approving the schema and its constraints, and the rule for cancelling an accepted swap; and ran, tested and
  reported on the app in my own environment.
