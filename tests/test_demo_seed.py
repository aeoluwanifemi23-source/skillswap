# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Checks for demo_seed.py: it must build a working demo database without touching the real one."""
import os
import tempfile
import unittest

import common  # noqa: F401  (puts the project folder on the import path)
from demo_seed import DEMO_PASSWORD, MEMBERS, seed
from helpers import find_matches
from werkzeug.security import check_password_hash


class DemoSeedTests(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "demo.db")
        self.db = seed(self.path)

    def user_id(self, username):
        return self.db.execute("SELECT id FROM users WHERE username = ?", username)[0]["id"]

    def test_creates_every_member_with_a_hashed_password(self):
        rows = self.db.execute("SELECT username, password_hash FROM users")
        self.assertEqual(len(rows), len(MEMBERS))
        for row in rows:
            self.assertNotEqual(row["password_hash"], DEMO_PASSWORD)
            self.assertTrue(check_password_hash(row["password_hash"], DEMO_PASSWORD))

    def test_demo_data_produces_the_matches_the_video_relies_on(self):
        found = find_matches(self.db, self.user_id("ada"))
        self.assertEqual([p["username"] for p in found["mutual"]], ["tunde"])
        self.assertEqual([p["username"] for p in found["teaches_you_only"]], ["kemi"])
        self.assertEqual([p["username"] for p in found["wants_from_you_only"]], ["sam"])

    def test_no_requests_sessions_or_reviews_are_pre_made(self):
        for table in ("swap_requests", "learning_sessions", "reviews"):
            self.assertEqual(self.db.execute(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"], 0)

    def test_refuses_to_overwrite_unless_reset(self):
        with self.assertRaises(SystemExit):
            seed(self.path)
        rebuilt = seed(self.path, reset=True)  # allowed, and rebuilds cleanly
        self.assertEqual(len(rebuilt.execute("SELECT id FROM users")), len(MEMBERS))


if __name__ == "__main__":
    unittest.main()
