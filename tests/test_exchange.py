# AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
"""Phase 5 checks: swap requests, status rules, sessions, reviews, and the dashboard.

Run from the project folder with:  python -m unittest discover -s tests -v
"""
import unittest
from datetime import datetime, timedelta

from common import (add_user, db, give_skills, login_as, make_session, make_swap, reset_members, skill_id,
                    skillswap, submit)
from helpers import check_request_action


def future(days=2):
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")


class World(unittest.TestCase):
    """Ada teaches Python and wants Blender. Tunde teaches Blender and wants Python. Zed is an unrelated outsider."""

    def setUp(self):
        reset_members()
        self.ada = add_user("ada")
        self.tunde = add_user("tunde")
        self.zed = add_user("zed")
        give_skills(self.ada, teach=["Python"], learn=["Blender"])
        give_skills(self.tunde, teach=["Blender"], learn=["Python"])
        give_skills(self.zed, teach=["Chess"], learn=["Guitar"])
        self.a, self.t, self.z = (skillswap.app.test_client() for _ in range(3))
        login_as(self.a, self.ada)
        login_as(self.t, self.tunde)
        login_as(self.z, self.zed)

    def status(self, request_id):
        return db.execute("SELECT status FROM swap_requests WHERE id = ?", request_id)[0]["status"]

    def session_row(self, session_id):
        return db.execute("SELECT * FROM learning_sessions WHERE id = ?", session_id)[0]

    def count(self, table):
        return db.execute(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]

    def html(self, client, path):
        response = client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def accepted_swap(self):
        return make_swap(self.ada, self.tunde, "Python", "Blender", status="accepted")


# ===========================================================================
class RequestCreationTests(World):
    def send(self, client=None, to=None, offered="Python", requested="Blender", message="", **extra):
        data = {"offered_skill_id": skill_id(offered) if offered else "", "requested_skill_id": skill_id(requested) if requested else "",
                "message": message}
        data.update(extra)
        return submit(client or self.a, f"/members/{to or self.tunde}/request", data)

    def test_valid_request_is_created_pending(self):
        response = self.send(message="Happy to swap!")
        self.assertEqual(response.status_code, 302)
        row = db.execute("SELECT * FROM swap_requests")[0]
        self.assertEqual((row["sender_id"], row["receiver_id"], row["status"]), (self.ada, self.tunde, "pending"))
        self.assertEqual((row["offered_skill_id"], row["requested_skill_id"]), (skill_id("Python"), skill_id("Blender")))
        self.assertEqual(row["message"], "Happy to swap!")
        self.assertTrue(response.headers["Location"].endswith(f"/requests/{row['id']}"))

    def test_form_page_preselects_the_matching_skills(self):
        html = self.html(self.a, f"/members/{self.tunde}/request")
        self.assertIn(f'<option value="{skill_id("Python")}" selected>', html)
        self.assertIn(f'<option value="{skill_id("Blender")}" selected>', html)

    def test_cannot_request_yourself(self):
        for response in (self.a.get(f"/members/{self.ada}/request"), submit(self.a, f"/members/{self.ada}/request", {})):
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.headers["Location"].endswith("/profile"))
        self.assertEqual(self.count("swap_requests"), 0)

    def test_unknown_member_is_404(self):
        self.assertEqual(self.a.get("/members/99999/request").status_code, 404)

    def test_must_offer_a_skill_you_teach(self):
        give_skills(self.tunde, teach=["Chess"])
        response = self.send(offered="Chess", requested="Blender")  # Ada does not teach Chess
        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose a skill that you teach", response.get_data(as_text=True))
        self.assertEqual(self.count("swap_requests"), 0)

    def test_must_ask_for_a_skill_they_teach(self):
        response = self.send(offered="Python", requested="Guitar")  # nobody teaches Guitar
        self.assertEqual(response.status_code, 400)
        response = self.send(offered="Python", requested="Python")  # Tunde LEARNS Python, he doesn't teach it
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count("swap_requests"), 0)

    def test_the_two_skills_must_differ(self):
        give_skills(self.tunde, teach=["SQL"])
        give_skills(self.ada, teach=["SQL"])
        response = self.send(offered="SQL", requested="SQL")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose two different skills", response.get_data(as_text=True))
        self.assertEqual(self.count("swap_requests"), 0)

    def test_tampered_or_missing_ids_are_rejected(self):
        for offered, requested in (("abc", "1"), ("", ""), ("99999", "99999"), ("-1", "0")):
            with self.subTest(offered=offered, requested=requested):
                response = submit(self.a, f"/members/{self.tunde}/request", {"offered_skill_id": offered, "requested_skill_id": requested})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.count("swap_requests"), 0)

    def test_message_limit_and_escaping(self):
        self.assertEqual(self.send(message="x" * 501).status_code, 400)
        self.assertEqual(self.count("swap_requests"), 0)
        self.send(message="<script>alert(1)</script>")
        html = self.html(self.t, "/requests")
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)

    def test_duplicate_pending_or_accepted_request_is_blocked(self):
        self.send()
        second = self.send()
        self.assertEqual(second.status_code, 400)
        self.assertIn("already have a pending or accepted request", second.get_data(as_text=True))
        db.execute("UPDATE swap_requests SET status = 'accepted'")
        self.assertEqual(self.send().status_code, 400)
        self.assertEqual(self.count("swap_requests"), 1)

    def test_can_ask_again_after_a_decline(self):
        self.send()
        db.execute("UPDATE swap_requests SET status = 'declined'")
        self.assertEqual(self.send().status_code, 302)
        self.assertEqual(self.count("swap_requests"), 2)

    def test_request_needs_csrf_and_login(self):
        data = {"offered_skill_id": skill_id("Python"), "requested_skill_id": skill_id("Blender")}
        self.assertEqual(self.a.post(f"/members/{self.tunde}/request", data=data).status_code, 400)
        anonymous = skillswap.app.test_client()
        response = submit(anonymous, f"/members/{self.tunde}/request", data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertEqual(self.count("swap_requests"), 0)

    def test_member_without_teach_skills_cannot_be_asked(self):
        learner = add_user("learner")
        give_skills(learner, learn=["Python"])
        html = self.html(self.a, f"/members/{learner}/request")
        self.assertIn("hasn't listed a skill they can teach", html)
        self.assertEqual(self.send(to=learner).status_code, 400)

    def test_you_need_a_skill_to_offer(self):
        newbie = add_user("newbie")
        client = skillswap.app.test_client()
        login_as(client, newbie)
        self.assertIn("Add a skill you can teach", self.html(client, f"/members/{self.tunde}/request"))
        self.assertEqual(self.send(client=client).status_code, 400)

    def test_profile_page_button_states(self):
        self.assertIn("Request a swap", self.html(self.a, f"/members/{self.tunde}"))
        self.send()
        html = self.html(self.a, f"/members/{self.tunde}")
        self.assertIn("You have a pending swap with tunde", html)
        self.assertNotIn(">Request a swap<", html)
        newbie = add_user("newbie2")
        client = skillswap.app.test_client()
        login_as(client, newbie)
        self.assertIn("add a skill you can teach", self.html(client, f"/members/{self.ada}"))


# ===========================================================================
class StatusRuleTests(World):
    def act(self, client, request_id, action, follow=False):
        return submit(client, f"/requests/{request_id}/{action}", follow=follow)

    def test_rule_table(self):
        allowed = {("accept", "pending", "receiver"), ("decline", "pending", "receiver"),
                   ("cancel", "pending", "sender"), ("cancel", "accepted", "sender"), ("cancel", "accepted", "receiver")}
        for action in ("accept", "decline", "cancel"):
            for status in ("pending", "accepted", "declined", "cancelled"):
                for role in ("sender", "receiver"):
                    with self.subTest(action=action, status=status, role=role):
                        result = check_request_action(action, status, role)
                        self.assertEqual(result is None, (action, status, role) in allowed)
        self.assertEqual(check_request_action("explode", "pending", "sender")[0], 404)

    def test_receiver_accepts_and_declines(self):
        first = make_swap(self.ada, self.tunde, "Python", "Blender")
        self.assertEqual(self.act(self.t, first, "accept").status_code, 302)
        self.assertEqual(self.status(first), "accepted")
        other = make_swap(self.zed, self.tunde, "Chess", "Blender")
        self.act(self.t, other, "decline")
        self.assertEqual(self.status(other), "declined")

    def test_sender_withdraws_pending_request(self):
        swap = make_swap(self.ada, self.tunde, "Python", "Blender")
        self.act(self.a, swap, "cancel")
        self.assertEqual(self.status(swap), "cancelled")

    def test_wrong_person_gets_403_and_nothing_changes(self):
        swap = make_swap(self.ada, self.tunde, "Python", "Blender")
        for client, action in ((self.a, "accept"), (self.a, "decline"), (self.t, "cancel")):
            with self.subTest(action=action):
                self.assertEqual(self.act(client, swap, action).status_code, 403)
        self.assertEqual(self.status(swap), "pending")

    def test_outsider_cannot_see_or_change_a_swap(self):
        swap = make_swap(self.ada, self.tunde, "Python", "Blender")
        self.assertEqual(self.z.get(f"/requests/{swap}").status_code, 404)
        for action in ("accept", "decline", "cancel"):
            self.assertEqual(self.act(self.z, swap, action).status_code, 404)
        self.assertEqual(submit(self.z, f"/requests/{swap}/sessions", {"topic": "x", "scheduled_at": future()}).status_code, 404)
        self.assertEqual(self.status(swap), "pending")

    def test_final_states_cannot_be_reopened(self):
        for final in ("declined", "cancelled"):
            swap = make_swap(self.ada, self.tunde, "Python", "Blender", status=final)
            for client, action in ((self.t, "accept"), (self.t, "decline"), (self.a, "cancel"), (self.t, "cancel")):
                with self.subTest(final=final, action=action):
                    response = self.act(client, swap, action, follow=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(self.status(swap), final)

    def test_accepted_swap_cannot_be_declined_or_accepted_again(self):
        swap = self.accepted_swap()
        response = self.act(self.t, swap, "decline", follow=True)
        self.assertIn("already been answered", response.get_data(as_text=True))
        self.act(self.t, swap, "accept")
        self.assertEqual(self.status(swap), "accepted")

    def test_either_person_can_cancel_an_accepted_swap_and_scheduled_sessions_are_cancelled(self):
        for client in (self.a, self.t):
            swap = self.accepted_swap()
            planned = make_session(swap, "Planned")
            self.act(client, swap, "cancel")
            self.assertEqual(self.status(swap), "cancelled")
            self.assertEqual(self.session_row(planned)["status"], "cancelled")

    def test_cannot_cancel_a_swap_that_has_a_completed_session(self):
        swap = self.accepted_swap()
        done = make_session(swap, "Done", status="completed", sender_ok=1, receiver_ok=1)
        planned = make_session(swap, "Planned")
        response = self.act(self.a, swap, "cancel", follow=True)
        self.assertIn("already been completed", response.get_data(as_text=True))
        self.assertEqual(self.status(swap), "accepted")
        self.assertEqual(self.session_row(done)["status"], "completed")
        self.assertEqual(self.session_row(planned)["status"], "scheduled")

    def test_unknown_action_and_wrong_method(self):
        swap = make_swap(self.ada, self.tunde, "Python", "Blender")
        self.assertEqual(self.act(self.t, swap, "delete").status_code, 404)
        self.assertEqual(self.t.get(f"/requests/{swap}/accept").status_code, 405)
        self.assertEqual(self.status(swap), "pending")

    def test_status_changes_need_csrf(self):
        swap = make_swap(self.ada, self.tunde, "Python", "Blender")
        self.assertEqual(self.t.post(f"/requests/{swap}/accept").status_code, 400)
        self.assertEqual(self.status(swap), "pending")

    def test_requests_page_splits_incoming_and_outgoing_with_badge(self):
        make_swap(self.ada, self.tunde, "Python", "Blender")
        outgoing_html = self.html(self.a, "/requests")
        incoming_html = self.html(self.t, "/requests")
        self.assertIn("Withdraw", outgoing_html)
        self.assertNotIn(">Accept<", outgoing_html)
        self.assertIn(">Accept<", incoming_html)
        self.assertIn(">Decline<", incoming_html)
        self.assertIn('class="nav-badge">1', incoming_html)
        self.assertNotIn("nav-badge", outgoing_html)

    def test_pending_requests_are_listed_first(self):
        make_swap(self.zed, self.tunde, "Chess", "Blender", status="declined")
        make_swap(self.ada, self.tunde, "Python", "Blender")
        html = self.html(self.t, "/requests")
        self.assertLess(html.index("ada"), html.index("zed"))


# ===========================================================================
class SessionTests(World):
    def schedule(self, client, swap, topic="Loops", when=None):
        return submit(client, f"/requests/{swap}/sessions", {"topic": topic, "scheduled_at": future() if when is None else when})

    def test_either_participant_can_schedule_on_an_accepted_swap(self):
        swap = self.accepted_swap()
        for client, topic in ((self.a, "From Ada"), (self.t, "From Tunde")):
            self.assertEqual(self.schedule(client, swap, topic).status_code, 302)
        rows = db.execute("SELECT topic, status, scheduled_at FROM learning_sessions ORDER BY id")
        self.assertEqual([r["topic"] for r in rows], ["From Ada", "From Tunde"])
        self.assertTrue(all(r["status"] == "scheduled" for r in rows))
        self.assertRegex(rows[0]["scheduled_at"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

    def test_only_accepted_swaps_can_have_sessions(self):
        for status in ("pending", "declined", "cancelled"):
            swap = make_swap(self.ada, self.tunde, "Python", "Blender", status=status)
            with self.subTest(status=status):
                response = self.schedule(self.a, swap)
                self.assertEqual(response.status_code, 302)
        self.assertEqual(self.count("learning_sessions"), 0)

    def test_session_form_validation(self):
        swap = self.accepted_swap()
        past = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        far = (datetime.now() + timedelta(days=400)).strftime("%Y-%m-%dT%H:%M")
        cases = [("", future(), "topic"), ("x" * 101, future(), "topic"), ("Fine", past, "passed"),
                 ("Fine", far, "within the next year"), ("Fine", "not-a-date", "valid date"), ("Fine", "", "valid date")]
        for topic, when, message in cases:
            with self.subTest(topic=topic[:10], when=when):
                response = self.schedule(self.a, swap, topic, when)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_data(as_text=True))
        self.assertEqual(self.count("learning_sessions"), 0)

    def test_session_form_keeps_what_was_typed(self):
        swap = self.accepted_swap()
        response = self.schedule(self.a, swap, "Keep me", "garbage")
        self.assertIn('value="Keep me"', response.get_data(as_text=True))

    def test_topic_is_escaped(self):
        swap = self.accepted_swap()
        self.schedule(self.a, swap, "<b>bold</b>")
        html = self.html(self.t, "/sessions")
        self.assertNotIn("<b>bold</b>", html)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt;", html)

    def test_session_needs_csrf(self):
        swap = self.accepted_swap()
        self.assertEqual(self.a.post(f"/requests/{swap}/sessions", data={"topic": "x", "scheduled_at": future()}).status_code, 400)
        self.assertEqual(self.count("learning_sessions"), 0)

    def test_completion_requires_both_people(self):
        swap = self.accepted_swap()
        session = make_session(swap)
        submit(self.a, f"/sessions/{session}/confirm")           # Ada (the sender) confirms
        row = self.session_row(session)
        self.assertEqual((row["status"], row["confirmed_by_sender"], row["confirmed_by_receiver"]), ("scheduled", 1, 0))
        submit(self.t, f"/sessions/{session}/confirm")           # Tunde confirms: now it completes
        row = self.session_row(session)
        self.assertEqual((row["status"], row["confirmed_by_sender"], row["confirmed_by_receiver"]), ("completed", 1, 1))

    def test_receiver_can_confirm_first(self):
        session = make_session(self.accepted_swap())
        submit(self.t, f"/sessions/{session}/confirm")
        row = self.session_row(session)
        self.assertEqual((row["status"], row["confirmed_by_sender"], row["confirmed_by_receiver"]), ("scheduled", 0, 1))

    def test_confirming_twice_changes_nothing(self):
        session = make_session(self.accepted_swap())
        submit(self.a, f"/sessions/{session}/confirm")
        response = submit(self.a, f"/sessions/{session}/confirm", follow=True)
        self.assertIn("already confirmed", response.get_data(as_text=True))
        self.assertEqual(self.session_row(session)["status"], "scheduled")

    def test_outsider_cannot_confirm_or_cancel(self):
        session = make_session(self.accepted_swap())
        self.assertEqual(submit(self.z, f"/sessions/{session}/confirm").status_code, 404)
        self.assertEqual(submit(self.z, f"/sessions/{session}/cancel").status_code, 404)
        row = self.session_row(session)
        self.assertEqual((row["status"], row["confirmed_by_sender"], row["confirmed_by_receiver"]), ("scheduled", 0, 0))

    def test_cannot_confirm_a_cancelled_session_or_one_in_a_cancelled_swap(self):
        swap = self.accepted_swap()
        cancelled = make_session(swap, status="cancelled")
        submit(self.a, f"/sessions/{cancelled}/confirm")
        self.assertEqual(self.session_row(cancelled)["confirmed_by_sender"], 0)
        dead_swap = make_swap(self.ada, self.tunde, "Python", "Blender", status="cancelled")
        orphan = make_session(dead_swap)
        submit(self.a, f"/sessions/{orphan}/confirm")
        self.assertEqual(self.session_row(orphan)["confirmed_by_sender"], 0)

    def test_either_person_can_cancel_a_scheduled_session_but_not_a_completed_one(self):
        swap = self.accepted_swap()
        one, two = make_session(swap), make_session(swap)
        done = make_session(swap, status="completed", sender_ok=1, receiver_ok=1)
        submit(self.a, f"/sessions/{one}/cancel")
        submit(self.t, f"/sessions/{two}/cancel")
        response = submit(self.a, f"/sessions/{done}/cancel", follow=True)
        self.assertEqual(self.session_row(one)["status"], "cancelled")
        self.assertEqual(self.session_row(two)["status"], "cancelled")
        self.assertEqual(self.session_row(done)["status"], "completed")
        self.assertIn("Only a scheduled session can be cancelled", response.get_data(as_text=True))

    def test_session_actions_need_csrf(self):
        session = make_session(self.accepted_swap())
        self.assertEqual(self.a.post(f"/sessions/{session}/confirm").status_code, 400)
        self.assertEqual(self.a.post(f"/sessions/{session}/cancel").status_code, 400)

    def test_redirect_target_is_whitelisted(self):
        swap = self.accepted_swap()
        session = make_session(swap)
        response = submit(self.a, f"/sessions/{session}/confirm", {"from": "http://evil.example/"})
        self.assertTrue(response.headers["Location"].endswith("/sessions"))
        session = make_session(swap)
        response = submit(self.a, f"/sessions/{session}/cancel", {"from": "request"})
        self.assertTrue(response.headers["Location"].endswith(f"/requests/{swap}"))

    def test_sessions_page_separates_the_three_states_and_shows_confirmations(self):
        swap = self.accepted_swap()
        make_session(swap, "Upcoming one", when="2031-01-01 09:00", sender_ok=1)
        make_session(swap, "Finished one", status="completed", sender_ok=1, receiver_ok=1)
        make_session(swap, "Dropped one", status="cancelled")
        html = self.html(self.a, "/sessions")
        at_scheduled = html.index('Scheduled <span class="count">')
        at_completed = html.index('Completed <span class="count">')
        at_cancelled = html.index('Cancelled <span class="count">')
        scheduled, completed, cancelled = html[at_scheduled:at_completed], html[at_completed:at_cancelled], html[at_cancelled:]
        self.assertIn("Upcoming one", scheduled)
        self.assertIn("Waiting for tunde to confirm too", scheduled)
        self.assertIn("Finished one", completed)
        self.assertIn("Dropped one", cancelled)
        self.assertNotIn("Finished one", scheduled)
        self.assertIn("It's your turn", self.html(self.t, "/sessions"))
        self.assertNotIn("Upcoming one", self.html(self.z, "/sessions"))   # outsiders see nothing of it

    def test_request_page_shows_schedule_form_only_for_accepted_swaps(self):
        swap = self.accepted_swap()
        self.assertIn("Schedule a session", self.html(self.a, f"/requests/{swap}"))
        pending = make_swap(self.ada, self.tunde, "Python", "Blender", status="pending")
        html = self.html(self.a, f"/requests/{pending}")
        self.assertNotIn("Schedule a session", html)
        self.assertIn("once the swap is accepted", html)


# ===========================================================================
class ReviewTests(World):
    def completed_swap(self):
        swap = self.accepted_swap()
        make_session(swap, "Done", status="completed", sender_ok=1, receiver_ok=1)
        return swap

    def review(self, client, swap, rating="5", comment="Great teacher.", **extra):
        data = {"rating": rating, "comment": comment}
        data.update(extra)
        return submit(client, f"/requests/{swap}/review", data)

    def review_count(self):
        return db.execute("SELECT COUNT(*) AS n FROM reviews")[0]["n"]

    def test_not_eligible_without_an_accepted_swap_and_a_completed_session(self):
        cases = {
            "pending": make_swap(self.ada, self.tunde, "Python", "Blender", status="pending"),
            "declined": make_swap(self.ada, self.tunde, "Python", "Blender", status="declined"),
            "no completed session": self.accepted_swap(),
        }
        for label, swap in cases.items():
            with self.subTest(label=label):
                self.assertEqual(self.a.get(f"/requests/{swap}/review").status_code, 302)
                self.assertEqual(self.review(self.a, swap).status_code, 302)
        scheduled_only = self.accepted_swap()
        make_session(scheduled_only, status="scheduled", sender_ok=1)       # one person confirmed: still not completed
        self.assertEqual(self.review(self.a, scheduled_only).status_code, 302)
        self.assertEqual(self.review_count(), 0)

    def test_both_participants_can_review_once_each(self):
        swap = self.completed_swap()
        self.assertEqual(self.review(self.a, swap, "5", "Patient and clear.").status_code, 302)
        self.assertEqual(self.review(self.t, swap, "4", "Good student.").status_code, 302)
        rows = db.execute("SELECT reviewer_id, reviewee_id, rating, comment FROM reviews ORDER BY id")
        self.assertEqual((rows[0]["reviewer_id"], rows[0]["reviewee_id"], rows[0]["rating"]), (self.ada, self.tunde, 5))
        self.assertEqual((rows[1]["reviewer_id"], rows[1]["reviewee_id"], rows[1]["rating"]), (self.tunde, self.ada, 4))

    def test_duplicate_review_is_refused(self):
        swap = self.completed_swap()
        self.review(self.a, swap, "5")
        response = submit(self.a, f"/requests/{swap}/review", {"rating": "1", "comment": "changed my mind"}, follow=True)
        self.assertIn("already reviewed", response.get_data(as_text=True))
        self.assertEqual(self.review_count(), 1)
        self.assertEqual(db.execute("SELECT rating FROM reviews")[0]["rating"], 5)

    def test_outsider_cannot_review(self):
        swap = self.completed_swap()
        self.assertEqual(self.z.get(f"/requests/{swap}/review").status_code, 404)
        self.assertEqual(self.review(self.z, swap).status_code, 404)
        self.assertEqual(self.review_count(), 0)

    def test_review_validation(self):
        swap = self.completed_swap()
        for rating in ("0", "6", "abc", "", "4.5", "-1"):
            with self.subTest(rating=rating):
                self.assertEqual(self.review(self.a, swap, rating).status_code, 400)
        response = self.review(self.a, swap, "5", "c" * 501)
        self.assertEqual(response.status_code, 400)
        self.assertIn("500 characters", response.get_data(as_text=True))
        self.assertEqual(self.review_count(), 0)

    def test_failed_review_keeps_the_comment(self):
        swap = self.completed_swap()
        response = self.review(self.a, swap, "", "Please keep this text")
        self.assertIn("Please keep this text", response.get_data(as_text=True))

    def test_the_reviewee_cannot_be_chosen_by_the_form(self):
        swap = self.completed_swap()
        self.review(self.a, swap, "5", "x", reviewee_id=str(self.ada), reviewer_id=str(self.zed))
        row = db.execute("SELECT reviewer_id, reviewee_id FROM reviews")[0]
        self.assertEqual((row["reviewer_id"], row["reviewee_id"]), (self.ada, self.tunde))

    def test_reviews_appear_on_the_right_profiles_with_average(self):
        swap = self.completed_swap()
        self.review(self.a, swap, "5", "Patient and clear.")
        other = make_swap(self.zed, self.tunde, "Chess", "Blender", status="accepted")
        make_session(other, status="completed", sender_ok=1, receiver_ok=1)
        self.review(self.z, other, "3", "Okay.")
        html = self.html(self.a, f"/members/{self.tunde}")
        self.assertIn("Patient and clear.", html)
        self.assertIn("Okay.", html)
        self.assertIn("4.0 average from 2 reviews", html)
        self.assertIn('aria-label="5 out of 5"', html)
        self.assertNotIn("Patient and clear.", self.html(self.t, f"/members/{self.ada}"))   # Ada received no reviews
        self.assertIn("No reviews yet", self.html(self.t, f"/members/{self.ada}"))
        self.assertIn("Patient and clear.", self.html(self.t, "/profile"))                   # Tunde sees his own on /profile

    def test_review_text_is_escaped(self):
        swap = self.completed_swap()
        self.review(self.a, swap, "5", "<script>alert(1)</script>")
        html = self.html(self.z, f"/members/{self.tunde}")
        self.assertNotIn("<script>alert(1)", html)
        self.assertIn("&lt;script&gt;", html)

    def test_review_button_states_on_the_request_page(self):
        swap = self.accepted_swap()
        self.assertIn("once at least one session has been confirmed by both", self.html(self.a, f"/requests/{swap}"))
        make_session(swap, status="completed", sender_ok=1, receiver_ok=1)
        self.assertIn("Leave a review", self.html(self.a, f"/requests/{swap}"))
        self.review(self.a, swap)
        html = self.html(self.a, f"/requests/{swap}")
        self.assertIn("You've reviewed this swap", html)
        self.assertNotIn("Leave a review", html)
        self.assertIn("Leave a review", self.html(self.t, f"/requests/{swap}"))   # Tunde hasn't reviewed yet

    def test_review_needs_csrf(self):
        swap = self.completed_swap()
        self.assertEqual(self.a.post(f"/requests/{swap}/review", data={"rating": "5"}).status_code, 400)
        self.assertEqual(self.review_count(), 0)


# ===========================================================================
class DashboardTests(World):
    def test_requires_login_and_login_lands_here(self):
        anonymous = skillswap.app.test_client()
        self.assertTrue(anonymous.get("/dashboard").headers["Location"].endswith("/login"))
        self.assertTrue(self.a.get("/").headers["Location"].endswith("/dashboard"))

    def test_new_member_sees_prompts_not_zeros_only(self):
        newbie = add_user("newbie")
        client = skillswap.app.test_client()
        login_as(client, newbie)
        html = self.html(client, "/dashboard")
        self.assertIn("Welcome back, newbie", html)
        self.assertIn("Your profile has no skills yet", html)
        self.assertIn("No matches yet", html)
        self.assertIn("Nothing waiting for you", html)
        self.assertIn("No sessions scheduled", html)

    def test_dashboard_shows_real_data(self):
        make_swap(self.tunde, self.ada, "Blender", "Python")        # waiting for Ada
        accepted = make_swap(self.ada, self.zed, "Python", "Chess", status="accepted")
        make_session(accepted, "Chess opening", when="2031-03-04 17:30")
        html = self.html(self.a, "/dashboard")
        self.assertIn("Your best matches", html)
        self.assertIn("@tunde", html)
        self.assertIn("Mutual match", html)
        self.assertIn("Requests waiting for you", html)
        self.assertIn("Chess opening", html)
        self.assertIn("Tue 04 Mar 2031, 17:30", html)
        stats = html.split('class="stat-row"')[1].split("</dl>")[0]
        self.assertIn("<dd>1</dd>", stats)      # skills taught and 1 waiting request

    def test_upcoming_only_lists_live_sessions_of_my_own_swaps(self):
        mine = self.accepted_swap()
        make_session(mine, "Visible", when="2031-01-01 09:00")
        make_session(mine, "Hidden cancelled", status="cancelled")
        make_session(mine, "Hidden completed", status="completed", sender_ok=1, receiver_ok=1)
        dead = make_swap(self.ada, self.tunde, "Python", "Blender", status="cancelled")
        make_session(dead, "Hidden dead swap")
        theirs = make_swap(self.zed, self.tunde, "Chess", "Blender", status="accepted")
        make_session(theirs, "Hidden not mine")
        html = self.html(self.a, "/dashboard")
        self.assertIn("Visible", html)
        for hidden in ("Hidden cancelled", "Hidden completed", "Hidden dead swap", "Hidden not mine"):
            self.assertNotIn(hidden, html)

    def test_dashboard_shows_rating_after_reviews(self):
        swap = self.accepted_swap()
        make_session(swap, status="completed", sender_ok=1, receiver_ok=1)
        db.execute("INSERT INTO reviews (reviewer_id, reviewee_id, request_id, rating) VALUES (?, ?, ?, 4)", self.tunde, self.ada, swap)
        self.assertIn("4.0 from 1 review", self.html(self.a, "/dashboard"))

    def test_nav_has_all_member_links(self):
        html = self.html(self.a, "/dashboard")
        for link in ("/dashboard", "/matches", "/explore", "/requests", "/sessions", "/profile"):
            self.assertIn(f'href="{link}"', html)


# ===========================================================================
class FullJourneyTest(World):
    """The whole story in one test, using only the website's own forms and routes."""

    def test_request_accept_schedule_confirm_review(self):
        # 1. Ada asks Tunde
        submit(self.a, f"/members/{self.tunde}/request", {
            "offered_skill_id": skill_id("Python"), "requested_skill_id": skill_id("Blender"), "message": "Swap?"})
        swap = db.execute("SELECT id FROM swap_requests")[0]["id"]
        self.assertEqual(self.status(swap), "pending")
        # 2. Tunde accepts
        submit(self.t, f"/requests/{swap}/accept")
        self.assertEqual(self.status(swap), "accepted")
        # 3. Tunde schedules, both confirm
        submit(self.t, f"/requests/{swap}/sessions", {"topic": "Python basics", "scheduled_at": future(1)})
        session = db.execute("SELECT id FROM learning_sessions")[0]["id"]
        submit(self.a, f"/sessions/{session}/confirm")
        self.assertEqual(self.session_row(session)["status"], "scheduled")
        submit(self.t, f"/sessions/{session}/confirm")
        self.assertEqual(self.session_row(session)["status"], "completed")
        # 4. Both review; the swap can no longer be cancelled
        submit(self.a, f"/requests/{swap}/review", {"rating": "5", "comment": "Brilliant."})
        submit(self.t, f"/requests/{swap}/review", {"rating": "4", "comment": "Quick learner."})
        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM reviews")[0]["n"], 2)
        submit(self.a, f"/requests/{swap}/cancel")
        self.assertEqual(self.status(swap), "accepted")
        self.assertIn("Brilliant.", self.html(self.z, f"/members/{self.tunde}"))


if __name__ == "__main__":
    unittest.main()
