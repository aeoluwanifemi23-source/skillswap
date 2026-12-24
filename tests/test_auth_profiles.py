# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Phase 3 checks: registration, login, logout, protected routes, profiles, and skill management.

Run from the project folder with:  python -m unittest discover -s tests -v
"""
import os
import re
import unittest

from common import db, skill_id, skillswap

PASSWORD = "correct horse battery"


def new_name():
    return "user_" + os.urandom(4).hex()


def token_from(client, path="/login"):
    """Load a page and read the CSRF token out of its meta tag, like a real browser form would."""
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([0-9a-f]+)"', html).group(1)


def post(client, path, data=None, page="/login"):
    """POST a form with a valid CSRF token."""
    data = dict(data or {})
    data["csrf_token"] = token_from(client, page)
    return client.post(path, data=data)


def register(client, username=None, password=PASSWORD, display_name="", confirmation=None):
    username = username or new_name()
    response = post(client, "/register", {
        "username": username, "display_name": display_name, "password": password,
        "confirmation": password if confirmation is None else confirmation}, page="/register")
    return username, response


def member():
    """A client that is already registered and logged in. Returns (client, username, user_id)."""
    client = skillswap.app.test_client()
    username, _ = register(client)
    user_id = db.execute("SELECT id FROM users WHERE username = ?", username)[0]["id"]
    return client, username, user_id


def count_users(username):
    return db.execute("SELECT COUNT(*) AS n FROM users WHERE username = ?", username)[0]["n"]


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.client = skillswap.app.test_client()

    def test_successful_registration_logs_in_and_redirects_to_dashboard(self):
        username, response = register(self.client)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/dashboard"))
        self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_password_is_hashed_not_stored(self):
        username, _ = register(self.client)
        stored = db.execute("SELECT password_hash FROM users WHERE username = ?", username)[0]["password_hash"]
        self.assertNotEqual(stored, PASSWORD)
        self.assertNotIn(PASSWORD, stored)
        self.assertRegex(stored, r"^(scrypt|pbkdf2):")

    def test_display_name_defaults_to_username(self):
        username, _ = register(self.client)
        row = db.execute("SELECT display_name FROM users WHERE username = ?", username)[0]
        self.assertEqual(row["display_name"], username)

    def test_custom_display_name_saved(self):
        username, _ = register(self.client, display_name="Ada Lovelace")
        row = db.execute("SELECT display_name FROM users WHERE username = ?", username)[0]
        self.assertEqual(row["display_name"], "Ada Lovelace")

    def test_duplicate_username_rejected_ignoring_case(self):
        username, _ = register(self.client)
        other = skillswap.app.test_client()
        _, response = register(other, username=username.upper())
        self.assertEqual(response.status_code, 400)
        self.assertIn("That username is taken", response.get_data(as_text=True))
        self.assertEqual(count_users(username), 1)

    def test_invalid_inputs_rejected_with_messages(self):
        cases = [
            ({"username": "ab"}, "3 to 30 characters"),
            ({"username": "has space"}, "3 to 30 characters"),
            ({"username": "x" * 31}, "3 to 30 characters"),
            ({"username": "bad;name"}, "3 to 30 characters"),
            ({"password": "short"}, "at least 8".replace("at least 8", "between 8 and 128")),
            ({"password": "p" * 129}, "between 8 and 128"),
            ({"confirmation": "something else"}, "don't match".replace("'", "&#39;")),
            ({"display_name": "d" * 51}, "between 1 and 50"),
        ]
        for override, message in cases:
            with self.subTest(override=override):
                username = new_name()
                fields = {"username": username, "display_name": "", "password": PASSWORD, "confirmation": PASSWORD}
                fields.update(override)
                if "password" in override and "confirmation" not in override:
                    fields["confirmation"] = fields["password"]
                client = skillswap.app.test_client()
                response = post(client, "/register", fields, page="/register")
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_data(as_text=True))
                if "username" not in override:
                    self.assertEqual(count_users(username), 0)

    def test_failed_registration_keeps_username_but_not_password(self):
        client = skillswap.app.test_client()
        username = new_name()
        response = post(client, "/register", {"username": username, "password": "short", "confirmation": "short"}, page="/register")
        html = response.get_data(as_text=True)
        self.assertIn(f'value="{username}"', html)
        self.assertNotIn('value="short"', html)

    def test_registration_without_csrf_token_rejected(self):
        response = self.client.post("/register", data={"username": new_name(), "password": PASSWORD, "confirmation": PASSWORD})
        self.assertEqual(response.status_code, 400)

    def test_sql_injection_style_username_is_just_rejected(self):
        response = post(self.client, "/register", {"username": "x'); DROP TABLE users;--", "password": PASSWORD, "confirmation": PASSWORD}, page="/register")
        self.assertEqual(response.status_code, 400)
        self.assertGreaterEqual(db.execute("SELECT COUNT(*) AS n FROM users")[0]["n"], 1)


class LoginLogoutTests(unittest.TestCase):
    def setUp(self):
        self.username = new_name()
        register(skillswap.app.test_client(), username=self.username)
        self.client = skillswap.app.test_client()

    def login(self, username, password=PASSWORD):
        return post(self.client, "/login", {"username": username, "password": password})

    def test_login_success(self):
        response = self.login(self.username)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_login_ignores_username_capitalisation(self):
        self.assertEqual(self.login(self.username.upper()).status_code, 302)

    def test_wrong_password_and_unknown_user_give_the_same_message(self):
        wrong_password = self.login(self.username, "not the password")
        unknown_user = self.login("nobody_" + os.urandom(3).hex())
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(unknown_user.status_code, 401)
        for response in (wrong_password, unknown_user):
            self.assertIn("Incorrect username or password.", response.get_data(as_text=True))
        self.assertEqual(self.client.get("/profile").status_code, 302)  # still logged out

    def test_sql_injection_attempt_does_not_log_in(self):
        for attack in ("' OR '1'='1", "' OR 1=1 --", self.username + "'--"):
            with self.subTest(attack=attack):
                self.assertEqual(self.login(attack, "x").status_code, 401)

    def test_login_issues_a_fresh_csrf_token_and_session(self):
        before = token_from(self.client, "/login")
        self.client.post("/login", data={"username": self.username, "password": PASSWORD, "csrf_token": before})
        after = token_from(self.client, "/profile")
        self.assertNotEqual(before, after)

    def test_login_without_csrf_token_rejected(self):
        response = self.client.post("/login", data={"username": self.username, "password": PASSWORD})
        self.assertEqual(response.status_code, 400)

    def test_logout_requires_post(self):
        self.login(self.username)
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/profile").status_code, 200)  # a GET did not log us out

    def test_logout_ends_the_session(self):
        self.login(self.username)
        response = post(self.client, "/logout", page="/profile")
        self.assertEqual(response.status_code, 302)
        profile = self.client.get("/profile")
        self.assertEqual(profile.status_code, 302)
        self.assertTrue(profile.headers["Location"].endswith("/login"))

    def test_logout_without_csrf_token_rejected(self):
        self.login(self.username)
        self.assertEqual(self.client.post("/logout").status_code, 400)
        self.assertEqual(self.client.get("/profile").status_code, 200)

    def test_logged_in_members_skip_register_login_and_landing(self):
        self.login(self.username)
        for path in ("/", "/login", "/register"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/dashboard"))

    def test_navigation_changes_with_login_state(self):
        logged_out = self.client.get("/login").get_data(as_text=True)
        self.assertIn("Register", logged_out)
        self.assertNotIn("Log out", logged_out)
        self.login(self.username)
        logged_in = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("Log out", logged_in)
        self.assertNotIn(">Register<", logged_in)
        self.assertIn('href="/dashboard"', logged_in)

    def test_session_for_deleted_account_is_dropped(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 987654321
        self.assertEqual(self.client.get("/profile").status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)


class ProtectedRouteTests(unittest.TestCase):
    def test_pages_redirect_to_login_when_logged_out(self):
        client = skillswap.app.test_client()
        for path in ("/profile", "/profile/edit"):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_actions_redirect_to_login_when_logged_out_even_with_valid_token(self):
        client = skillswap.app.test_client()
        for path in ("/profile/edit", "/profile/skills", "/profile/skills/1/switch", "/profile/skills/1/remove"):
            with self.subTest(path=path):
                response = post(client, path, {"display_name": "x", "skill_id": "1", "skill_type": "teach"})
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.client, self.username, self.user_id = member()

    def edit(self, display_name, bio):
        return post(self.client, "/profile/edit", {"display_name": display_name, "bio": bio}, page="/profile/edit")

    def test_edit_profile_saves_and_shows(self):
        response = self.edit("Tunde O.", "I like 3D art and wasting weekends on shaders.")
        self.assertEqual(response.status_code, 302)
        html = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("Tunde O.", html)
        self.assertIn("I like 3D art and wasting weekends on shaders.", html)

    def test_edit_profile_validation(self):
        self.assertEqual(self.edit("", "bio").status_code, 400)
        self.assertEqual(self.edit("x" * 51, "bio").status_code, 400)
        self.assertEqual(self.edit("Fine", "b" * 501).status_code, 400)
        row = db.execute("SELECT display_name, bio FROM users WHERE id = ?", self.user_id)[0]
        self.assertEqual(row["display_name"], self.username)
        self.assertEqual(row["bio"], "")

    def test_bio_is_escaped_so_scripts_cannot_run(self):
        self.edit("Fine", "<script>alert(1)</script>")
        html = self.client.get("/profile").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_cannot_edit_another_members_profile_by_adding_an_id_field(self):
        other_client, other_name, other_id = member()
        post(self.client, "/profile/edit", {"display_name": "Hacked", "bio": "x", "id": str(other_id), "user_id": str(other_id)}, page="/profile/edit")
        other = db.execute("SELECT display_name, bio FROM users WHERE id = ?", other_id)[0]
        self.assertEqual(other["display_name"], other_name)
        self.assertEqual(other["bio"], "")
        self.assertEqual(db.execute("SELECT display_name FROM users WHERE id = ?", self.user_id)[0]["display_name"], "Hacked")

    def test_empty_profile_shows_helpful_empty_states(self):
        html = self.client.get("/profile").get_data(as_text=True)
        self.assertIn("You haven't written a bio yet", html)
        self.assertIn("Add something you could teach", html)
        self.assertIn("Add something you'd like a partner to teach you", html)


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.client, self.username, self.user_id = member()
        self.python, self.blender, self.chess = skill_id("Python"), skill_id("Blender"), skill_id("Chess")

    def add(self, skill, skill_type):
        return post(self.client, "/profile/skills", {"skill_id": str(skill), "skill_type": skill_type}, page="/profile")

    def entries(self):
        return db.execute("SELECT id, skill_id, skill_type FROM user_skills WHERE user_id = ? ORDER BY id", self.user_id)

    def test_add_teach_and_learn_skills_and_see_them_on_the_right_side(self):
        self.add(self.python, "teach")
        self.add(self.blender, "learn")
        html = self.client.get("/profile").get_data(as_text=True)
        teach_section = html.split("Skills you can teach")[1].split("Skills you want to learn")[0]
        learn_section = html.split("Skills you want to learn")[1].split("Add a skill")[0]
        self.assertIn("Python", teach_section)
        self.assertNotIn("Blender", teach_section)
        self.assertIn("Blender", learn_section)
        self.assertNotIn("Python", learn_section)

    def test_skills_already_added_are_not_offered_again(self):
        self.add(self.python, "teach")
        html = self.client.get("/profile").get_data(as_text=True)
        self.assertNotIn(f'<option value="{self.python}">', html)
        self.assertIn(f'<option value="{self.blender}">', html)

    def test_adding_the_same_skill_twice_keeps_one_row(self):
        self.add(self.python, "teach")
        response = self.add(self.python, "learn")  # tampered request: the page wouldn't offer this
        self.assertEqual(response.status_code, 302)
        rows = [r for r in self.entries() if r["skill_id"] == self.python]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["skill_type"], "teach")

    def test_invalid_skill_requests_change_nothing(self):
        for skill, skill_type in (("abc", "teach"), ("99999", "teach"), ("", "teach"), (str(self.python), "both"), (str(self.python), "")):
            with self.subTest(skill=skill, skill_type=skill_type):
                post(self.client, "/profile/skills", {"skill_id": skill, "skill_type": skill_type}, page="/profile")
        self.assertEqual(self.entries(), [])

    def test_switch_moves_skill_between_lists(self):
        self.add(self.python, "teach")
        entry = self.entries()[0]
        post(self.client, f"/profile/skills/{entry['id']}/switch", page="/profile")
        self.assertEqual(self.entries()[0]["skill_type"], "learn")
        post(self.client, f"/profile/skills/{entry['id']}/switch", page="/profile")
        self.assertEqual(self.entries()[0]["skill_type"], "teach")

    def test_remove_skill(self):
        self.add(self.python, "teach")
        entry = self.entries()[0]
        post(self.client, f"/profile/skills/{entry['id']}/remove", page="/profile")
        self.assertEqual(self.entries(), [])
        # and it can be added again afterwards
        self.add(self.python, "learn")
        self.assertEqual(len(self.entries()), 1)

    def test_cannot_switch_or_remove_another_members_skill(self):
        other_client, _, other_id = member()
        post(other_client, "/profile/skills", {"skill_id": str(self.chess), "skill_type": "teach"}, page="/profile")
        victim = db.execute("SELECT id, skill_type FROM user_skills WHERE user_id = ?", other_id)[0]

        for action in ("switch", "remove"):
            with self.subTest(action=action):
                response = post(self.client, f"/profile/skills/{victim['id']}/{action}", page="/profile")
                self.assertEqual(response.status_code, 404)
        still_there = db.execute("SELECT skill_type FROM user_skills WHERE id = ?", victim["id"])
        self.assertEqual(len(still_there), 1)
        self.assertEqual(still_there[0]["skill_type"], "teach")

    def test_unknown_entry_returns_404(self):
        self.assertEqual(post(self.client, "/profile/skills/999999/remove", page="/profile").status_code, 404)

    def test_skill_actions_need_csrf_token(self):
        self.add(self.python, "teach")
        entry = self.entries()[0]
        self.assertEqual(self.client.post(f"/profile/skills/{entry['id']}/remove").status_code, 400)
        self.assertEqual(self.client.post("/profile/skills", data={"skill_id": str(self.chess), "skill_type": "teach"}).status_code, 400)
        self.assertEqual(len(self.entries()), 1)

    def test_all_catalogue_skills_appear_in_the_picker_for_a_new_member(self):
        total = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        html = self.client.get("/profile").get_data(as_text=True)
        self.assertEqual(len(re.findall(r'<option value="\d+">', html)), total)


if __name__ == "__main__":
    unittest.main()
