# SkillSwap testing

Two kinds of testing: **automated tests** (run by the computer) and the **manual checklist** below (you tick each item
yourself, in the browser).

## 1. Automated tests

```bash
python -m unittest discover -s tests -v
```

Expected result: `Ran 176 tests` and `OK`. The tests build a temporary database, so your real `skillswap.db` is never touched.

| File | What it covers |
|---|---|
| `tests/test_foundation.py` | Database tables and constraints, CSRF protection, error pages, the landing page |
| `tests/test_auth_profiles.py` | Registration, login, logout, protected pages, profile editing, skill management, tampering attempts |
| `tests/test_discovery.py` | Matching logic, Explore search and filters, skill pages, member profiles |
| `tests/test_exchange.py` | Swap requests, every legal and illegal status change, sessions, mutual confirmation, reviews, dashboard, a full journey |
| `tests/test_security.py` | Whole-app checks that read the route list (every POST needs a token, every page needs login, security headers), input limits |
| `tests/test_demo_seed.py` | The demo data script |

## 2. Manual checklist

Use **two accounts at once**: your normal browser window for member A and a private window for member B. To get
ready-made members, run `python demo_seed.py` and then `SKILLSWAP_DB=demo.db flask run --debug`. The demo members are
`ada`, `tunde`, `kemi` and `sam`, all with the password `demo-password-123`.

### A. First run
- [ ] `python init_db.py` prints six tables and "Skills in catalogue: 41", and running it a second time still works
- [ ] `flask run --debug` starts without errors and the landing page opens, fully styled (navy background, indigo buttons)
- [ ] The landing page shows the example match, five steps, and a skill count that matches the database
- [ ] The browser tab shows the SkillSwap icon

### B. Accounts
- [ ] Register with a new username: you land on your dashboard with a welcome message
- [ ] A taken username (try different capitals) shows "That username is taken"
- [ ] A 2-letter username, a username with a space, a 7-character password, and mismatched passwords each show their own message and keep your username in the box
- [ ] Leave Display name blank: your username is used
- [ ] Log out, then log in with the right details (capitalisation of the username doesn't matter)
- [ ] A wrong password and an unknown username give the same message
- [ ] While logged out, /dashboard, /profile, /requests and /sessions each send you to the login page
- [ ] While logged in, opening /logout in the address bar says the action isn't available and keeps you logged in
- [ ] After logging out, the browser's Back button does not show private pages

### C. Profile and skills
- [ ] Edit profile: change the name and bio, watch the character counter, save
- [ ] An empty display name and a 501-character bio each show an error
- [ ] Add a skill you teach and a skill you want to learn: each appears in the right column
- [ ] Skills you've added disappear from the "Add a skill" menu
- [ ] "Move to learn" and "Move to teach" switch a skill between columns
- [ ] Remove asks "Are you sure?", and the skill disappears after you accept (and stays if you cancel)

### D. Explore and member pages
- [ ] Explore lists all skills by category with "N can teach, N want to learn" counts that never include you
- [ ] Searching part of a name in lower case finds the skill. A search with no results shows a friendly message
- [ ] Searching `%` or `_` finds nothing (they are treated as ordinary characters)
- [ ] A category button filters the list, and search and category work together
- [ ] A skill page lists other members who teach it, never you and never someone who only wants to learn it
- [ ] A member's profile shows bio, skills, "How your skills fit", and reviews, but no Edit button and no private data
- [ ] An address with a made-up member or skill number shows the friendly error page

### E. Matches
- [ ] With no skills added, Matches tells you to add some
- [ ] Someone who teaches what you want and wants what you teach is a **Mutual match** with a badge and the skills named
- [ ] Someone who only teaches what you want is under "Can teach you"; someone who only wants what you teach is under "Want to learn from you"
- [ ] Members with no overlap, and you, never appear
- [ ] Change a skill on the other account, reload Matches, and the result changes

### F. Swap requests
- [ ] From B's profile, Request a swap opens a form with the matching skills already selected
- [ ] The first menu lists only skills A teaches and the second only skills B teaches
- [ ] Sending the request shows it as Pending, and sending the same one again is refused
- [ ] B's Requests link shows a number badge, and the Requests page offers Accept and Decline
- [ ] A sees Withdraw instead of Accept and Decline
- [ ] B declines one request and accepts another. A declined request cannot be accepted afterwards
- [ ] A third account opening the request's address gets the friendly error page

### G. Sessions
- [ ] On an accepted swap, schedule a session with a topic and a future time
- [ ] A time that has passed shows an error and keeps what you typed
- [ ] Pending, declined and cancelled swaps show no schedule form
- [ ] The session appears under **Scheduled** with "Neither of you has confirmed yet"
- [ ] A confirms: it stays Scheduled and says it's waiting for B. B's page says "It's your turn"
- [ ] B confirms: the session moves to **Completed**, and neither person could complete it alone
- [ ] Cancelling a different session moves it to **Cancelled**
- [ ] Double-clicking Schedule creates only one session

### H. Cancelling a swap
- [ ] On an accepted swap with no completed session, either person can Cancel swap, and its scheduled sessions become Cancelled
- [ ] Once a session is Completed, the Cancel swap button is gone

### I. Reviews
- [ ] Before a completed session, the swap page says reviews open later
- [ ] After completion, both people see Leave a review. The rating is required and the comment optional
- [ ] A second review of the same swap is not possible
- [ ] The review shows on the reviewed member's profile with stars, the average, and the count

### J. Dashboard
- [ ] Logging in lands on the Dashboard, with a welcome message, four counts, best matches, waiting requests, and upcoming sessions
- [ ] A brand-new account sees friendly prompts instead of blank boxes
- [ ] The navigation shows the current page and the badge for waiting requests

### K. Look, feel, keyboard and unusual input
- [ ] Press Tab once: "Skip to main content" is highlighted. Press Enter and the highlight moves into the page
- [ ] Every link and button can be reached with Tab and used with Enter or Space, with a visible highlight
- [ ] On the login page, typing the details and pressing Enter logs you in
- [ ] Phone width (about 390 px) and small phone (about 320 px): the menu button works and no page scrolls sideways
- [ ] A 50-letter display name with no spaces and a 500-letter bio do not break any page
- [ ] A name with accents or emoji saves and displays correctly
- [ ] An address that doesn't exist shows the friendly error page, not a stack trace
- [ ] If any page looks plain white, press F12, open the Console tab, and look for "Content Security Policy" messages

## 3. Before you submit

- [ ] All automated tests pass in **your** Codespace (not only in mine)
- [ ] The README names your demo video's URL and describes every file you wrote
- [ ] Every source file still has its AI-assistance comment, and you have read and understood them (see `ARCHITECTURE.md`)
- [ ] `skillswap.db`, `.secret_key` and `demo.db` are not in your submission (they are in `.gitignore`)
