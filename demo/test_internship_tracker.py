"""Tests for the simulated internship tracker.

Run from the demo directory with:  python -m unittest -v
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from internship_tracker import (  # noqa: E402
    InternshipTracker,
    Posting,
    SearchConfig,
    SourceBudget,
    SourceScan,
    match_tier,
    save_and_verify,
    start_window_reason,
)

CONFIG = SearchConfig(locations=frozenset({"Example City", "Example City South"}))
BOARD, LIST = "Example Job Board", "Example Internship List"


def post(source=BOARD, company="Example Company A", title="Software Engineering Intern",
         location="Example City", board_job_id="board-001", hemisphere="north"):
    return Posting(source, company, title, location, board_job_id, hemisphere)


def scan(source, *postings, ok=True):
    return SourceScan(source, ok, tuple(postings))


def reasons(diff):
    return sorted(h["reason"] for h in diff.hidden)


class IdentityTests(unittest.TestCase):
    def test_same_role_from_two_sources_is_one_row(self):
        t = InternshipTracker(CONFIG)
        diff = t.apply_scan([scan(BOARD, post()),
                             scan(LIST, post(source=LIST, board_job_id=None))])
        self.assertEqual(len(t.roles), 1)
        self.assertEqual(len(diff.new), 1)
        self.assertEqual(next(iter(t.roles.values())).sources, {BOARD, LIST})

    def test_board_id_match_survives_title_edit(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        diff = t.apply_scan([scan(BOARD, post(title="Software Engineering Intern (Summer)"))])
        self.assertEqual(diff.new, [])
        self.assertEqual(len(t.roles), 1)

    def test_rescan_is_idempotent(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        before = t.snapshot()
        diff = t.apply_scan([scan(BOARD, post())])
        self.assertFalse(diff.has_changes())
        self.assertEqual(t.snapshot(), before)


class FilterTests(unittest.TestCase):
    def test_non_internship_wrong_location_and_non_tech_hidden_with_reason(self):
        t = InternshipTracker(CONFIG)
        diff = t.apply_scan([scan(BOARD, post(title="Senior Engineer", board_job_id="b2"),
                                  post(location="Other City", board_job_id="b3"),
                                  post(title="Marketing Intern", board_job_id="b4"))])
        self.assertEqual(t.roles, {})
        self.assertEqual(reasons(diff),
                         ["location_mismatch", "not_a_target_role", "not_an_internship"])


class StartWindowTests(unittest.TestCase):
    def check(self, title, hemisphere="north"):
        return start_window_reason(post(title=title, hemisphere=hemisphere), CONFIG)

    def test_northern_summer_fits(self):
        self.assertIsNone(self.check("Summer 2027 Software Intern"))

    def test_northern_fall_and_spring_do_not_fit(self):
        self.assertEqual(self.check("Fall 2027 Software Intern"), "start_outside_window")
        self.assertEqual(self.check("Spring 2027 Software Intern"), "start_outside_window")

    def test_southern_seasons_are_read_the_southern_way(self):
        self.assertIsNone(self.check("Winter 2027 Software Intern", "south"))
        self.assertIsNone(self.check("Mid-year 2027 Software Intern", "south"))
        self.assertEqual(self.check("Summer 2027 Software Intern", "south"),
                         "start_outside_window")

    def test_past_year_only_titles_hidden(self):
        self.assertEqual(self.check("2026 Start Software Intern"), "start_outside_window")
        self.assertEqual(self.check("Summer 2026 Software Intern"), "start_outside_window")

    def test_unstated_term_stays_visible(self):
        self.assertIsNone(self.check("Software Engineering Intern"))


class MatchTierTests(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(match_tier("Backend Engineering Intern"), "Strong")
        self.assertEqual(match_tier("AI Research Intern"), "Strong")
        self.assertEqual(match_tier("Forward Deployed Engineer Intern"), "Strong")
        self.assertEqual(match_tier("Cloud Platform Intern"), "Good")
        self.assertEqual(match_tier("QA Test Intern"), "Fair")
        self.assertIsNone(match_tier("Marketing Intern"))

    def test_short_keyword_matches_whole_words_only(self):
        self.assertIsNone(match_tier("Maintenance Intern"))

    def test_ordered_best_match_first(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post(title="QA Test Intern", board_job_id="b1"),
                           post(title="Backend Intern", board_job_id="b2"),
                           post(title="Cloud Intern", board_job_id="b3"))])
        self.assertEqual([r.match for r in t.ordered()], ["Strong", "Good", "Fair"])


class ClosingTests(unittest.TestCase):
    def test_closes_only_after_two_consecutive_misses(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        self.assertEqual(t.apply_scan([scan(BOARD)]).closed, [])
        role_id = next(iter(t.roles))
        self.assertEqual(t.apply_scan([scan(BOARD)]).closed, [role_id])
        self.assertEqual(t.roles[role_id].posting_state, "closed")

    def test_failed_source_never_closes_anything(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        for _ in range(5):
            diff = t.apply_scan([scan(BOARD, ok=False)])
            self.assertEqual(diff.closed, [])
            self.assertEqual(diff.skipped_sources, [BOARD])
        self.assertEqual(next(iter(t.roles.values())).posting_state, "open")

    def test_miss_counter_resets_when_role_reappears(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        t.apply_scan([scan(BOARD)])           # miss 1
        t.apply_scan([scan(BOARD, post())])   # seen again, reset
        self.assertEqual(t.apply_scan([scan(BOARD)]).closed, [])  # miss 1 again

    def test_closed_role_reopens_if_listed_again(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        t.apply_scan([scan(BOARD)])
        t.apply_scan([scan(BOARD)])
        diff = t.apply_scan([scan(BOARD, post())])
        self.assertEqual(len(diff.reopened), 1)


class OwnershipTests(unittest.TestCase):
    def close(self, t):
        t.apply_scan([scan(BOARD)])
        t.apply_scan([scan(BOARD)])

    def test_new_role_starts_new_and_closes_to_closed(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        role = next(iter(t.roles.values()))
        self.assertEqual(role.status, "New")
        self.close(t)
        self.assertEqual(role.status, "Closed")

    def test_scan_never_overwrites_human_status(self):
        for status in ("Approved", "Applied", "Interviewing", "Offer", "Rejected"):
            t = InternshipTracker(CONFIG)
            t.apply_scan([scan(BOARD, post())])
            role_id = next(iter(t.roles))
            t.mark(role_id, status)
            t.apply_scan([scan(BOARD, post())])
            self.close(t)
            self.assertEqual(t.roles[role_id].status, status)

    def test_unknown_status_rejected(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        with self.assertRaises(ValueError):
            t.mark(next(iter(t.roles)), "Auto-applied")


class SourceBudgetTests(unittest.TestCase):
    def test_pauses_after_three_refusals_in_a_row(self):
        budget = SourceBudget(max_requests=100)
        for _ in range(3):
            self.assertTrue(budget.allow())
            budget.record(refused=True)
        self.assertFalse(budget.allow())

    def test_success_resets_refusal_count(self):
        budget = SourceBudget(max_requests=100)
        for refused in (True, True, False, True, True):
            self.assertTrue(budget.allow())
            budget.record(refused=refused)
        self.assertTrue(budget.allow())

    def test_request_cap(self):
        budget = SourceBudget(max_requests=2)
        self.assertTrue(budget.allow())
        self.assertTrue(budget.allow())
        self.assertFalse(budget.allow())


class PersistenceTests(unittest.TestCase):
    def test_save_and_verify(self):
        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        self.assertTrue(save_and_verify(t, {}))

    def test_verify_fails_on_bad_store(self):
        class BrokenStore(dict):
            def __setitem__(self, key, value):  # silently drops writes
                pass

        t = InternshipTracker(CONFIG)
        t.apply_scan([scan(BOARD, post())])
        self.assertFalse(save_and_verify(t, BrokenStore()))


if __name__ == "__main__":
    unittest.main()
