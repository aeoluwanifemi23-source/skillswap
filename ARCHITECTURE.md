# How SkillSwap works

A guide for understanding, and explaining, the project. Read it with the code open beside it.

## 1. The big picture

```
 Browser  ──HTTP──>  Flask (app.py)  ──SQL (cs50.SQL)──>  SQLite file (skillswap.db)
    ^                    │   uses helpers.py for rules and checks
    └──── HTML page <────┘   built from Jinja templates + Bootstrap + styles.css + app.js
```

Every page is built on the server. The browser asks for a URL, Flask runs one Python function (a *route*), the function
asks the database questions, and Jinja fills a template with the answers. Forms send data back with POST, the route
checks it, changes the database, and redirects to a page that shows the result. JavaScript only adds small touches.

## 2. Suggested reading order

1. `schema.sql`: the six tables. Everything else is built on these.
2. `init_db.py`: how the database file gets created (short).
3. `helpers.py`: the rules, with almost no web code in it. Read `check_request_action`, `find_matches`, the validators.
4. `app.py` top section: configuration, `before_request` hooks, `after_request` headers, error handler.
5. `app.py` accounts and profile routes (`register`, `login`, `profile`, `add_skill`).
6. `app.py` discovery routes (`explore`, `skill_detail`, `member_profile`, `matches`).
7. `app.py` exchange routes (`new_request`, `change_request`, `create_session`, `confirm_session`, `review_swap`).
8. `templates/layout.html`, then `index.html`, then `request_detail.html` (the busiest page).
9. `tests/test_exchange.py`: the tests read like a description of the rules.

## 3. The life of one request

What happens when Tunde clicks **Accept** on a swap (`POST /requests/5/accept`):

1. **`check_csrf`** (runs before every request): is this a POST? Then the form's token must equal the one in the session
   cookie, or the request ends with a 400.
2. **`load_current_user`**: the session cookie holds a user id. Look that user up and keep them in `g.user`.
3. **`@login_required`**: no user? Redirect to the login page.
4. **`change_request`** runs. **`get_my_swap`** loads swap 5 only if Tunde is its sender or receiver (otherwise 404).
5. **`check_request_action("accept", status, role)`** answers: may this person do this, from this status?
6. The change is one SQL statement, `UPDATE swap_requests SET status = ? WHERE id = ? AND status = ?`. The last
   condition means that if something else changed it a moment ago, zero rows change and the app tells the user.
7. A message is saved with `flash`, and the route redirects to the swap page (**Post/Redirect/Get**), so refreshing the
   page does not send the form again.
8. **`add_headers`** (after every request) attaches the security headers.

## 4. The database

```
users ──< user_skills >── skills
  │ │
  │ └──< swap_requests >── skills (offered, requested)
  │            │
  │            ├──< learning_sessions
  │            └──< reviews >── users (reviewer, reviewee)
```

- `user_skills` links a member to a catalogue skill as `teach` or `learn`. `UNIQUE (user_id, skill_id)` means one
  relationship per skill.
- `swap_requests` has a sender, a receiver, the skill the sender offers, the skill they ask for, and a status. Checks:
  sender ≠ receiver, offered ≠ requested, status must be one of four values. A partial unique index stops the same
  request being pending twice.
- `learning_sessions` belongs to a swap. It has two confirmation columns, and a `CHECK` that `completed` requires both.
- `reviews` has `UNIQUE (reviewer_id, request_id)` (one review per person per swap) and `reviewer ≠ reviewee`.
- Indexes exist where the app searches often: requests by receiver or sender and status, skills by type, sessions by
  time, reviews by the reviewed member.

**Why both Python checks and database rules?** Python gives friendly messages. The database is the last line of
defence: even a bug in Python cannot save a self-review or a completed session with one confirmation.

## 5. Features at a glance

| Feature | Where it lives | What to understand |
|---|---|---|
| Registration and login | `register`, `login`, `logout` in `app.py`, `validate_registration` | Passwords are hashed, never stored. A wrong username and a wrong password give the same message. `session.clear()` at login. |
| Profiles and skills | `profile`, `edit_profile`, `add_skill`, `switch_skill`, `remove_skill` | The member id always comes from the session, never from the form. Another member's entry returns 404. |
| Explore and search | `explore`, `skill_detail`, `escape_like` | User text goes in as a `?` parameter. `%` and `_` are escaped so they are searched for literally. |
| Matching | `find_matches` in `helpers.py`, `matches` | Two queries join `user_skills` to itself: who teaches what I learn, who learns what I teach. Appearing in both means "mutual". |
| Swap requests | `new_request`, `change_request`, `check_request_action` | One function decides every legal status change. The `AND status = ?` guard handles double clicks. |
| Sessions | `create_session`, `confirm_session`, `cancel_session` | Two confirmation columns. `completed` only when both are 1. |
| Reviews | `review_swap`, `review_problem`, `get_reviews` | Eligible only after a completed session. The reviewee is taken from the swap, not the form. |
| Dashboard | `dashboard` | Reuses `find_matches` and the same SQL fragments (`SWAP_SELECT`, `SESSION_SELECT`) as other pages. |

## 6. Security: each protection and the attack it stops

| Protection | Attack it blocks |
|---|---|
| Password hashing (`generate_password_hash`) | Someone who reads the database learns nobody's password |
| `?` placeholders everywhere | SQL injection (typing SQL into a form) |
| Jinja auto-escaping | Cross-site scripting (a bio containing `<script>`) |
| CSRF token on every POST | Another website making your browser submit a form to SkillSwap |
| `login_required` and ownership checks | Opening a page or acting on someone else's data by guessing a URL |
| 404 for other people's swaps | Learning that a private swap exists |
| `session.clear()` at login | Session fixation |
| Content security policy | Injected or third-party scripts running on the page |
| 64 KB request limit | Huge requests used to slow the server |
| `HttpOnly` and `SameSite=Lax` cookie | Scripts reading the cookie, and cross-site form posts |

## 7. Questions you should be able to answer

1. *Why does the database store a password hash?* So a leaked database does not reveal passwords, and a hash can't be
   turned back into the password. Login re-hashes what you type and compares.
2. *What is SQL injection, and where would it be possible here?* Building SQL by pasting user text into a string.
   Every query uses `?` placeholders, so the text is always treated as data.
3. *What is CSRF, and how does the token help?* A malicious site makes your logged-in browser send a request. It can't
   read your session, so it can't include the matching token.
4. *Why is logout a POST?* A link can be triggered by another site. A POST needs the CSRF token.
5. *Why does `login` give the same error for a wrong username and a wrong password?* So it can't be used to find out which
   usernames exist.
6. *Why does a swap you aren't part of return 404 and not 403?* 403 would confirm it exists.
7. *How can neither person complete a session alone?* There are two confirmation columns. The status only changes to
   completed when both are set, and a database `CHECK` refuses it otherwise.
8. *What does `UPDATE ... WHERE status = ?` protect against?* Two clicks at once, or an out-of-date page: only the first
   change succeeds.
9. *How does matching work?* Two queries find who teaches what you want and who wants what you teach. Members in both
   lists are mutual matches and rank first.
10. *Why can't you teach and learn the same skill?* `UNIQUE (user_id, skill_id)`. It keeps each member's relationship to
    a skill unambiguous.
11. *Why store `offered_skill_id` and `requested_skill_id` on a request?* A request is a trade of two specific skills, and
    the server can verify each person really teaches theirs.
12. *What is a foreign key, and how do you know they are enforced?* A column that must point at a real row elsewhere.
    A test inserts a row pointing at a missing parent and expects it to fail.
13. *Why does the app redirect after a POST?* Post/Redirect/Get: refreshing the result page doesn't resubmit the form.
14. *What is `g`?* Flask's per-request storage. `load_current_user` puts the member there for the routes to use.
15. *Why a `before_request` function for CSRF and not a check in each route?* It can't be forgotten. A test then proves
    every POST route is covered.
16. *What does the content security policy do?* It tells the browser which sources scripts and styles may come from.
17. *Why wrap long words in CSS?* A 50-letter name with no spaces pushed pages sideways, found by testing with extreme data.
18. *What would you change first with more time?* (Your own answer. Ideas: password reset, a login attempt limit, email
    notifications, time-zone handling.)

## 8. Make it yours: small changes to write yourself

The best way to own code is to change it. Each of these is small, and the tests tell you whether you got it right.

1. **Longer passwords.** Change the minimum from 8 to 10 in `validate_registration` (and the matching `minlength` and
   hint text in `register.html`). Run the tests: which fail, and why? Update them.
2. **A new skill.** Add a line to `seed.sql`, run `python init_db.py` (it is safe to repeat), and find your skill in Explore.
3. **Fewer matches per section.** Change `MATCHES_PER_SECTION` from 24 to 12, then update the test that expects 24.
4. **Sort Explore.** Add a `?sort=popular` option that orders skills by how many members teach them. Touch the SQL in
   `explore`, add a link in `explore.html`, and write a test.
5. **Confirm only after the session time.** Change `confirm_session` so a session can't be confirmed before its
   scheduled time. This is a real design decision, so write down what it makes harder for a demo and for members.
6. **A 'member since' line on your own profile.** Template only: copy the line from `member_profile.html`.

Cite any help you use for these in a code comment, as the course requires.
