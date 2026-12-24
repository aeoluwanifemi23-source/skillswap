# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Phase 2 checks: database schema, constraints, CSRF protection, and the landing page.

Run from the project folder with:  python -m unittest discover -s tests -v
"""
import os
import unittest

from common import add_user, db, skill_id, skillswap
from init_db import init_database, init_postgres
from common import POSTGRES_URL, TEST_DB


class SchemaTests(unittest.TestCase):
    def test_all_tables_exist(self):
        if POSTGRES_URL:
            rows = db.execute("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = 'public'")
        else:
            rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        names = {row["name"] for row in rows}
        for table in ("users", "skills", "user_skills", "swap_requests", "learning_sessions", "reviews"):
            self.assertIn(table, names)

    def test_seed_is_idempotent(self):
        before = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        # Running setup twice must not duplicate anything
        if POSTGRES_URL:
            init_postgres(POSTGRES_URL)
        else:
            init_database(TEST_DB)
        after = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        self.assertGreater(before, 30)
        self.assertEqual(before, after)

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(ValueError):
            db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (9999, 1, 'teach')")

    def test_usernames_unique_ignoring_case(self):
        add_user("casey")
        with self.assertRaises(ValueError):
            add_user("CASEY")

    def test_username_length_rule(self):
        with self.assertRaises(ValueError):
            add_user("ab")

    def test_user_cannot_teach_and_learn_same_skill(self):
        uid = add_user("dana")
        sid = skill_id("Python")
        db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, 'teach')", uid, sid)
        with self.assertRaises(ValueError):
            db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, 'learn')", uid, sid)

    def test_invalid_skill_type_rejected(self):
        uid = add_user("eli")
        with self.assertRaises(ValueError):
            db.execute("INSERT INTO user_skills (user_id, skill_id, skill_type) VALUES (?, ?, 'both')", uid, skill_id("Chess"))


class SwapRequestTests(unittest.TestCase):
    def setUp(self):
        db.execute("DELETE FROM reviews")
        db.execute("DELETE FROM learning_sessions")
        db.execute("DELETE FROM swap_requests")
        self.a = add_user(f"sender{os.urandom(3).hex()}")
        self.b = add_user(f"receiver{os.urandom(3).hex()}")
        self.python, self.blender = skill_id("Python"), skill_id("Blender")

    def insert_request(self, sender, receiver, offered, requested, status="pending"):
        return db.execute(
            "INSERT INTO swap_requests (sender_id, receiver_id, offered_skill_id, requested_skill_id, status) VALUES (?, ?, ?, ?, ?)",
            sender, receiver, offered, requested, status)

    def test_valid_request(self):
        self.assertTrue(self.insert_request(self.a, self.b, self.python, self.blender))

    def test_cannot_request_yourself(self):
        with self.assertRaises(ValueError):
            self.insert_request(self.a, self.a, self.python, self.blender)

    def test_offered_and_requested_must_differ(self):
        with self.assertRaises(ValueError):
            self.insert_request(self.a, self.b, self.python, self.python)

    def test_invalid_status_rejected(self):
        with self.assertRaises(ValueError):
            self.insert_request(self.a, self.b, self.python, self.blender, status="maybe")

    def test_duplicate_pending_request_blocked_but_new_one_allowed_after_decline(self):
        first = self.insert_request(self.a, self.b, self.python, self.blender)
        with self.assertRaises(ValueError):
            self.insert_request(self.a, self.b, self.python, self.blender)
        db.execute("UPDATE swap_requests SET status = 'declined' WHERE id = ?", first)
        self.assertTrue(self.insert_request(self.a, self.b, self.python, self.blender))

    def test_session_cannot_be_completed_without_both_confirmations(self):
        request_id = self.insert_request(self.a, self.b, self.python, self.blender, status="accepted")
        with self.assertRaises(ValueError):
            db.execute(
                "INSERT INTO learning_sessions (request_id, scheduled_at, topic, status, confirmed_by_sender, confirmed_by_receiver) "
                "VALUES (?, '2026-11-01 10:00', 'Variables', 'completed', 1, 0)", request_id)
        self.assertTrue(db.execute(
            "INSERT INTO learning_sessions (request_id, scheduled_at, topic, status, confirmed_by_sender, confirmed_by_receiver) "
            "VALUES (?, '2026-11-01 10:00', 'Variables', 'completed', 1, 1)", request_id))

    def test_review_rules(self):
        request_id = self.insert_request(self.a, self.b, self.python, self.blender, status="accepted")
        with self.assertRaises(ValueError):  # rating out of range
            db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating) VALUES (?, ?, ?, 6)", self.a, self.b, request_id)
        with self.assertRaises(ValueError):  # reviewing yourself
            db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating) VALUES (?, ?, ?, 5)", self.a, self.a, request_id)
        db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating) VALUES (?, ?, ?, 5)", self.a, self.b, request_id)
        with self.assertRaises(ValueError):  # duplicate review for the same exchange
            db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating) VALUES (?, ?, ?, 4)", self.a, self.b, request_id)


class WebTests(unittest.TestCase):
    def setUp(self):
        self.client = skillswap.app.test_client()

    def test_landing_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Trade a skill you have for one you want.", response.data)

    def test_landing_page_skill_count_matches_database(self):
        count = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        self.assertIn(f"Pick from {count} skills".encode(), self.client.get("/").data)

    def test_unknown_page_shows_friendly_404(self):
        response = self.client.get("/no-such-page")
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"couldn&#39;t find that page", response.data)
        self.assertNotIn(b"Traceback", response.data)

    def test_post_without_csrf_token_is_rejected(self):
        self.assertEqual(self.client.post("/_test_post").status_code, 400)

    def test_post_with_wrong_csrf_token_is_rejected(self):
        self.client.get("/")  # starts a session and token
        self.assertEqual(self.client.post("/_test_post", data={"csrf_token": "wrong"}).status_code, 400)

    def test_post_with_valid_csrf_token_is_accepted(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "abc123"
        self.assertEqual(self.client.post("/_test_post", data={"csrf_token": "abc123"}).status_code, 200)

    def test_csrf_header_accepted_for_fetch_requests(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "abc123"
        self.assertEqual(self.client.post("/_test_post", headers={"X-CSRFToken": "abc123"}).status_code, 200)

    def test_forms_page_embeds_token_meta_tag(self):
        self.assertIn(b'name="csrf-token"', self.client.get("/").data)

    def test_security_headers_and_cookie_flags(self):
        response = self.client.get("/")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_register_and_login_pages_are_real_forms(self):
        for path in ("/register", "/login"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'name="csrf_token"', response.data)
            self.assertNotIn(b"built yet", response.data)

    def test_static_assets_served(self):
        self.assertEqual(self.client.get("/static/css/styles.css").status_code, 200)
        self.assertEqual(self.client.get("/static/js/app.js").status_code, 200)


if __name__ == "__main__":
    unittest.main()
