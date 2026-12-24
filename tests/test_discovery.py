# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Phase 4 checks: matching logic, Explore search and filters, skill pages, and member profiles.

Run from the project folder with:  python -m unittest discover -s tests -v
"""
import re
import unittest
from urllib.parse import quote

from common import add_user, db, give_skills, login_as, reset_members, skill_id, skillswap
from helpers import escape_like, find_matches


def names(people):
    return [p["display_name"] for p in people]


def card_names(html):
    """The skill names shown as cards on the Explore page."""
    return re.findall(r'skill-card-name">([^<]+)<', html)


class MatchingLogicTests(unittest.TestCase):
    def setUp(self):
        reset_members()
        self.ada = add_user("ada")

    def test_mutual_match_found_with_the_right_skills(self):
        tunde = add_user("tunde")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(tunde, teach=["Blender"], learn=["Python"])
        result = find_matches(db, self.ada)
        self.assertEqual(names(result["mutual"]), ["tunde"])
        self.assertEqual(result["mutual"][0]["teaches_you"], ["Blender"])
        self.assertEqual(result["mutual"][0]["wants_from_you"], ["Python"])
        # and it is symmetric
        self.assertEqual(names(find_matches(db, tunde)["mutual"]), ["ada"])

    def test_one_way_matches_are_separated_from_mutual(self):
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        teacher_only = add_user("blender_pro")      # teaches Blender, wants nothing from Ada
        learner_only = add_user("python_student")   # wants Python, teaches nothing Ada wants
        give_skills(teacher_only, teach=["Blender"])
        give_skills(learner_only, learn=["Python"])
        result = find_matches(db, self.ada)
        self.assertEqual(result["mutual"], [])
        self.assertEqual(names(result["teaches_you_only"]), ["blender_pro"])
        self.assertEqual(names(result["wants_from_you_only"]), ["python_student"])

    def test_never_matches_a_member_with_themselves(self):
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        result = find_matches(db, self.ada)
        self.assertNotIn(self.ada, result["by_id"])
        self.assertEqual(result["mutual"] + result["teaches_you_only"] + result["wants_from_you_only"], [])

    def test_unrelated_members_are_not_matched(self):
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        other = add_user("chef")
        give_skills(other, teach=["Cooking"], learn=["Chess"])
        self.assertEqual(find_matches(db, self.ada)["by_id"], {})

    def test_skill_direction_matters(self):
        """Someone who LEARNS Blender is not a teacher of Blender."""
        give_skills(self.ada, learn=["Blender"])
        fellow_learner = add_user("fellow")
        give_skills(fellow_learner, learn=["Blender"])
        self.assertEqual(find_matches(db, self.ada)["by_id"], {})

    def test_member_with_no_skills_has_no_matches(self):
        add_user("someone")
        result = find_matches(db, self.ada)
        self.assertEqual((result["mutual"], result["teaches_you_only"], result["wants_from_you_only"]), ([], [], []))

    def test_more_shared_skills_rank_higher_and_ties_are_stable(self):
        give_skills(self.ada, teach=["Python", "SQL"], learn=["Blender", "Figma"])
        one = add_user("one_overlap")
        two = add_user("two_overlaps")
        give_skills(one, teach=["Blender"], learn=["Python"])
        give_skills(two, teach=["Blender", "Figma"], learn=["Python", "SQL"])
        self.assertEqual(names(find_matches(db, self.ada)["mutual"]), ["two_overlaps", "one_overlap"])
        # equal scores: alphabetical, repeated calls give the same order
        a = add_user("aaa_tie")
        b = add_user("bbb_tie")
        for u in (a, b):
            give_skills(u, teach=["Blender"], learn=["Python"])
        order = names(find_matches(db, self.ada)["mutual"])
        self.assertEqual(order[1:], ["aaa_tie", "bbb_tie", "one_overlap"])
        self.assertEqual(order, names(find_matches(db, self.ada)["mutual"]))

    def test_matches_follow_database_changes(self):
        tunde = add_user("tunde")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(tunde, teach=["Blender"], learn=["Python"])
        self.assertEqual(len(find_matches(db, self.ada)["mutual"]), 1)
        db.execute("DELETE FROM user_skills WHERE user_id = ? AND skill_id = ?", tunde, skill_id("Blender"))
        result = find_matches(db, self.ada)
        self.assertEqual(result["mutual"], [])
        self.assertEqual(names(result["wants_from_you_only"]), ["tunde"])

    def test_escape_like(self):
        self.assertEqual(escape_like("50%_off!"), "50!%!_off!!")


class DiscoveryPageTests(unittest.TestCase):
    def setUp(self):
        reset_members()
        self.client = skillswap.app.test_client()
        self.ada = add_user("ada")
        login_as(self.client, self.ada)

    def html(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    # ---- access control
    def test_pages_require_login(self):
        anonymous = skillswap.app.test_client()
        for path in ("/explore", "/matches", "/skills/1", "/members/1"):
            with self.subTest(path=path):
                response = anonymous.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/login"))

    # ---- explore
    def test_explore_lists_every_catalogue_skill(self):
        total = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        html = self.html("/explore")
        self.assertIn(f"{total} skills in the catalogue", html)
        for name in ("Python", "Blender", "Yoruba", "Fitness Training"):
            self.assertIn(name, html)

    def test_search_is_case_insensitive_and_partial(self):
        html = self.html("/explore?q=pYTh")
        self.assertIn("1 skill found", html)
        self.assertIn("Python", html)
        self.assertNotIn("Blender", html)

    def test_search_with_no_results_shows_empty_state(self):
        html = self.html("/explore?q=zzzz")
        self.assertIn("No skills match that search", html)
        self.assertIn("0 skills found", html)

    def test_search_wildcards_are_literal_not_special(self):
        for tricky in ("%", "_", "!", "%%"):
            with self.subTest(q=tricky):
                self.assertIn("0 skills found", self.html("/explore?q=" + tricky))

    def test_search_survives_sql_injection_attempts(self):
        for attack in ("' OR '1'='1", "x'; DROP TABLE skills;--", '" OR ""="'):
            with self.subTest(attack=attack):
                self.assertIn("0 skills found", self.html("/explore?q=" + quote(attack)))
        self.assertGreater(db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"], 30)

    def test_search_text_is_escaped_in_the_page(self):
        html = self.html("/explore?q=%3Cscript%3Ealert(1)%3C/script%3E")
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)

    def test_category_filter_and_unknown_category(self):
        html = self.html("/explore?category=Music")
        self.assertIn("4 skills found in Music", html)
        self.assertEqual(sorted(card_names(html)), ["Guitar", "Music Production", "Piano", "Singing"])
        # a category that doesn't exist is ignored, so every skill is listed
        total = db.execute("SELECT COUNT(*) AS n FROM skills")[0]["n"]
        self.assertEqual(len(card_names(self.html("/explore?category=Not%20Real"))), total)

    def test_search_and_category_combine(self):
        html = self.html("/explore?q=a&category=Music")
        self.assertEqual(sorted(card_names(html)), ["Guitar", "Piano"])   # Singing and Music Production have no 'a'
        self.assertIn("2 skills found for", html)

    def test_counts_reflect_real_data_and_exclude_you(self):
        tunde, chef = add_user("tunde"), add_user("chef")
        give_skills(self.ada, teach=["Python"])           # you: must not be counted
        give_skills(tunde, teach=["Python"], learn=["Blender"])
        give_skills(chef, learn=["Python"])
        html = self.html("/explore?q=Python")
        self.assertIn("1 can teach", html)
        self.assertIn("1 want to learn", html)

    # ---- skill detail
    def test_skill_page_lists_other_teachers_only(self):
        tunde, learner = add_user("tunde"), add_user("learner")
        give_skills(self.ada, teach=["Python"])
        give_skills(tunde, teach=["Python", "Blender"])
        give_skills(learner, learn=["Python"])
        html = self.html(f"/skills/{skill_id('Python')}")
        self.assertIn("tunde", html)
        self.assertNotIn("@learner", html)   # wants to learn it, doesn't teach it
        self.assertNotIn("@ada", html)       # you are not listed among the teachers
        self.assertIn("You teach this skill too", html)
        self.assertIn("1 want to learn it", html)

    def test_skill_page_marks_what_a_teacher_wants_from_you(self):
        tunde = add_user("tunde")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(tunde, teach=["Blender"], learn=["Python"])
        html = self.html(f"/skills/{skill_id('Blender')}")
        self.assertIn("Mutual match", html)
        self.assertIn("Wants to learn from you", html)

    def test_skill_page_empty_state_and_unknown_skill(self):
        html = self.html(f"/skills/{skill_id('Chess')}")
        self.assertIn("Nobody else teaches Chess yet", html)
        self.assertEqual(self.client.get("/skills/99999").status_code, 404)
        self.assertEqual(self.client.get("/skills/abc").status_code, 404)

    # ---- matches page
    def test_matches_page_shows_sections_from_real_rows(self):
        mutual, teacher, learner = add_user("tunde"), add_user("blender_pro"), add_user("python_student")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(mutual, teach=["Blender"], learn=["Python"])
        give_skills(teacher, teach=["Blender"])
        give_skills(learner, learn=["Python"])
        html = self.html("/matches")
        self.assertIn("Mutual matches", html)
        self.assertIn("Can teach you", html)
        self.assertIn("Want to learn from you", html)
        for who in ("@tunde", "@blender_pro", "@python_student"):
            self.assertIn(who, html)
        self.assertLess(html.index("@tunde"), html.index("@blender_pro"))   # mutual comes first
        self.assertNotIn("@ada", html)

    def test_matches_page_empty_states(self):
        self.assertIn("Matches are built from your skills", self.html("/matches"))
        give_skills(self.ada, teach=["Python"])
        html = self.html("/matches")
        self.assertIn("haven't added a skill you want to learn", html)
        self.assertIn("No matches yet", html)

    def test_matches_never_show_other_members_private_data(self):
        tunde = add_user("tunde")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(tunde, teach=["Blender"], learn=["Python"])
        html = self.html("/matches")
        self.assertNotIn("password", html.lower())
        self.assertNotIn(">hash<", html)

    # ---- member profiles
    def test_member_profile_shows_skills_and_fit(self):
        tunde = add_user("tunde")
        db.execute("UPDATE users SET bio = ? WHERE id = ?", "I make 3D art.", tunde)
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(tunde, teach=["Blender"], learn=["Python"])
        html = self.html(f"/members/{tunde}")
        self.assertIn("I make 3D art.", html)
        self.assertIn("Can teach you:", html)
        self.assertIn("Wants to learn from you:", html)
        self.assertNotIn("Edit profile", html)

    def test_member_profile_without_overlap_and_private_fields(self):
        other = add_user("stranger")
        html = self.html(f"/members/{other}")
        self.assertIn("You don't have a matching skill yet", html)
        self.assertNotIn("password", html.lower())

    def test_own_member_page_redirects_to_profile(self):
        response = self.client.get(f"/members/{self.ada}")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/profile"))

    def test_unknown_member_is_404_and_bio_is_escaped(self):
        self.assertEqual(self.client.get("/members/99999").status_code, 404)
        evil = add_user("evil")
        db.execute("UPDATE users SET bio = ? WHERE id = ?", "<script>alert(1)</script>", evil)
        html = self.html(f"/members/{evil}")
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)

    def test_navigation_links_for_members(self):
        html = self.html("/matches")
        self.assertIn('href="/explore"', html)
        self.assertIn('href="/matches"', html)
        self.assertIn('aria-current="page"', html)


if __name__ == "__main__":
    unittest.main()
