# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Phase 6 checks that cover the WHOLE app: every route, every form, every response.

Instead of testing routes one at a time, these tests read the app's own list of routes, so a route
added later is checked automatically. Run with:  python -m unittest discover -s tests -v
"""
import re
import unittest
from datetime import datetime, timedelta

from common import add_user, db, give_skills, login_as, make_swap, reset_members, skillswap, submit
from helpers import has_control_characters, validate_display_name, validate_profile, validate_session_form, validate_swap_message

PUBLIC_PAGES = {"index", "register", "login"}


def app_routes():
    """Yield (endpoint, methods, example_path) for every route except static files and test-only routes."""
    for rule in skillswap.app.url_map.iter_rules():
        if rule.endpoint == "static" or rule.endpoint.startswith("_test"):
            continue
        path = re.sub(r"<int:[^>]+>", "1", rule.rule).replace("<action>", "accept")
        yield rule.endpoint, rule.methods, path


class EveryRouteTests(unittest.TestCase):
    def setUp(self):
        reset_members()
        self.user = add_user("someone")
        self.member = skillswap.app.test_client()
        login_as(self.member, self.user)
        self.anonymous = skillswap.app.test_client()

    def test_the_route_list_is_not_empty(self):
        self.assertGreater(len(list(app_routes())), 20)

    def test_every_post_route_rejects_a_missing_csrf_token(self):
        checked = 0
        for endpoint, methods, path in app_routes():
            if "POST" not in methods:
                continue
            for label, client in (("member", self.member), ("anonymous", self.anonymous)):
                with self.subTest(endpoint=endpoint, who=label):
                    self.assertEqual(client.post(path, data={}).status_code, 400)
            checked += 1
        self.assertGreaterEqual(checked, 12)

    def test_every_post_route_rejects_a_wrong_csrf_token(self):
        for endpoint, methods, path in app_routes():
            if "POST" in methods:
                with self.subTest(endpoint=endpoint):
                    self.member.get("/dashboard")
                    self.assertEqual(self.member.post(path, data={"csrf_token": "forged"}).status_code, 400)

    def test_every_page_except_the_public_ones_requires_login(self):
        checked = 0
        for endpoint, methods, path in app_routes():
            if "GET" not in methods or endpoint in PUBLIC_PAGES:
                continue
            with self.subTest(endpoint=endpoint):
                response = self.anonymous.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))
            checked += 1
        self.assertGreaterEqual(checked, 12)

    def test_post_actions_need_login_even_with_a_valid_token(self):
        for endpoint, methods, path in app_routes():
            if "POST" in methods and endpoint not in PUBLIC_PAGES and endpoint != "logout":
                with self.subTest(endpoint=endpoint):
                    response = submit(self.anonymous, path, {})
                    self.assertEqual(response.status_code, 302)
                    self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_state_changing_routes_are_never_reachable_by_get(self):
        for endpoint, methods, path in app_routes():
            if "POST" in methods and "GET" not in methods:
                with self.subTest(endpoint=endpoint):
                    self.assertEqual(self.member.get(path).status_code, 405)

    def test_every_page_sends_the_security_headers(self):
        pages = ["/", "/login", "/register", "/dashboard", "/profile", "/explore", "/matches", "/requests", "/sessions", "/nope"]
        for path in pages:
            with self.subTest(path=path):
                headers = self.member.get(path).headers
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertEqual(headers["X-Frame-Options"], "DENY")
                self.assertEqual(headers["Referrer-Policy"], "same-origin")
                policy = headers["Content-Security-Policy"]
                self.assertIn("default-src 'self'", policy)
                self.assertIn("frame-ancestors 'none'", policy)
                self.assertNotIn("unsafe-inline", policy)
                self.assertNotIn("unsafe-eval", policy)

    def test_no_template_uses_inline_scripts_or_style_attributes(self):
        """The strict content policy blocks these, so none may sneak into a template."""
        import glob
        for filename in glob.glob("templates/*.html"):
            source = open(filename).read()
            with self.subTest(template=filename):
                self.assertNotRegex(source, r"<script(?![^>]*\bsrc=)")
                self.assertNotRegex(source, r'\sstyle="')
                self.assertNotRegex(source, r"\son(click|submit|change|load)=")

    def test_oversized_requests_are_refused(self):
        response = self.member.post("/profile/edit", data={"display_name": "x", "bio": "b" * 70000, "csrf_token": "t"})
        self.assertEqual(response.status_code, 413)
        self.assertIn("too large", response.get_data(as_text=True))

    def test_favicon_is_served(self):
        self.assertEqual(self.member.get("/static/images/favicon.svg").status_code, 200)
        self.assertIn("favicon.svg", self.anonymous.get("/login").get_data(as_text=True))

    def test_cookie_flags(self):
        cookie = self.anonymous.get("/login").headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertFalse(skillswap.app.config["SESSION_COOKIE_SECURE"])   # off by default so plain-HTTP local runs work


class ControlCharacterTests(unittest.TestCase):
    def test_detector(self):
        self.assertTrue(has_control_characters("bad\x00name"))
        self.assertTrue(has_control_characters("line\nbreak"))
        self.assertFalse(has_control_characters("line\nbreak", allow_newlines=True))
        self.assertTrue(has_control_characters("bell\x07", allow_newlines=True))
        self.assertFalse(has_control_characters("Ada Lovelace, \u00c9milie, \u5f20\u4f1f, \U0001F600"))

    def test_validators_use_it(self):
        errors = {}
        validate_display_name("Ada\x07", errors)
        self.assertIn("display_name", errors)
        self.assertIn("bio", validate_profile("Ada", "ok\x00"))
        self.assertIn("message", validate_swap_message("hi\x1b"))
        self.assertIn("topic", validate_session_form("top\nic", (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"))[1])

    def test_normal_unicode_names_are_allowed(self):
        errors = {}
        for name in ("Chidinma", "\u00c9milie", "\u5f20\u4f1f", "Ada \U0001F600"):
            validate_display_name(name, errors)
        self.assertEqual(errors, {})

    def test_forms_reject_control_characters_end_to_end(self):
        reset_members()
        user = add_user("ctl")
        client = skillswap.app.test_client()
        login_as(client, user)
        response = submit(client, "/profile/edit", {"display_name": "Ada\x07", "bio": ""})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(db.execute("SELECT display_name FROM users WHERE id = ?", user)[0]["display_name"], "ctl")


class LimitsAndDuplicatesTests(unittest.TestCase):
    def setUp(self):
        reset_members()

    def test_matches_page_cuts_long_lists_and_says_so(self):
        me = add_user("viewer")
        give_skills(me, learn=["Blender"])
        for number in range(30):
            give_skills(add_user(f"teacher{number:02d}"), teach=["Blender"])
        client = skillswap.app.test_client()
        login_as(client, me)
        html = client.get("/matches").get_data(as_text=True)
        self.assertEqual(html.count('class="member-card"'), 24)
        self.assertIn("Showing the 24 best matches of 30", html)
        self.assertIn('<span class="count">30</span>', html)

    def test_identical_scheduled_session_is_refused(self):
        ada, tunde = add_user("ada"), add_user("tunde")
        give_skills(ada, teach=["Python"])
        give_skills(tunde, teach=["Blender"])
        swap = make_swap(ada, tunde, "Python", "Blender", status="accepted")
        client = skillswap.app.test_client()
        login_as(client, ada)
        data = {"topic": "Loops", "scheduled_at": (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")}
        self.assertEqual(submit(client, f"/requests/{swap}/sessions", data).status_code, 302)
        second = submit(client, f"/requests/{swap}/sessions", data)
        self.assertEqual(second.status_code, 400)
        self.assertIn("already scheduled a session", second.get_data(as_text=True))
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM learning_sessions")[0]["n"], 1)


if __name__ == "__main__":
    unittest.main()
