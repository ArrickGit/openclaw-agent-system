"""Tests for the simulated media-library workflow.

Run from the demo directory with:  python -m unittest -v
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from media_library import (  # noqa: E402
    GB,
    RESERVE,
    DiscFolder,
    Drive,
    NoRoom,
    Playlist,
    choose_titles,
    convert_disc,
    is_decoy,
    output_ok,
    pick_drive,
    plan_tidy,
)


class PickDriveTest(unittest.TestCase):
    def test_fills_first_drive_while_it_has_room(self):
        drives = [Drive("d1", free=RESERVE + 10 * GB), Drive("d2", free=5000 * GB)]
        self.assertEqual(pick_drive(drives).name, "d1")

    def test_pending_downloads_count_against_room(self):
        drives = [Drive("d1", free=RESERVE + 10 * GB, pending=20 * GB), Drive("d2", free=5000 * GB)]
        self.assertEqual(pick_drive(drives).name, "d2")

    def test_new_season_stays_with_its_show(self):
        drives = [Drive("d1", free=5000 * GB), Drive("d2", free=5000 * GB, folders=frozenset({"Show"}))]
        self.assertEqual(pick_drive(drives, "Show").name, "d2")

    def test_show_drive_without_room_falls_back(self):
        drives = [Drive("d1", free=5000 * GB), Drive("d2", free=RESERVE - 1, folders=frozenset({"Show"}))]
        self.assertEqual(pick_drive(drives, "Show").name, "d1")

    def test_refuses_when_every_drive_is_full(self):
        with self.assertRaises(NoRoom):
            pick_drive([Drive("d1", free=RESERVE - 1), Drive("d2", free=RESERVE - 1)])


class PlaylistTest(unittest.TestCase):
    def test_loop_of_one_clip_is_a_decoy(self):
        self.assertTrue(is_decoy(Playlist("p", ("x",) * 200, 36000)))

    def test_real_programme_is_not_a_decoy(self):
        self.assertFalse(is_decoy(Playlist("p", ("a", "b", "c", "d"), 7200)))

    def test_short_playlists_are_never_called_decoys(self):
        self.assertFalse(is_decoy(Playlist("p", ("a", "a"), 60)))

    def test_decoy_never_wins_even_if_longest(self):
        main, _ = choose_titles([Playlist("decoy", ("x",) * 200, 36000),
                                 Playlist("film", ("a", "b"), 7200)])
        self.assertEqual(main.name, "film")

    def test_extras_skip_short_and_overlapping_playlists(self):
        main, extras = choose_titles([
            Playlist("film", ("a", "b"), 7200),
            Playlist("same-film-other-angle", ("a", "c"), 7100),   # shares a clip with the film
            Playlist("making-of", ("m",), 900),
            Playlist("logo", ("l",), 20),                           # too short
        ])
        self.assertEqual([p.name for p in extras], ["making-of"])

    def test_no_playable_playlist(self):
        with self.assertRaises(ValueError):
            choose_titles([Playlist("menu", ("x",) * 10, 600), Playlist("audio", ("a",), 600, has_video=False)])


class ConvertDiscTest(unittest.TestCase):
    def disc(self):
        return DiscFolder("Example Film (2020)", [Playlist("film", ("a", "b"), 7200),
                                                  Playlist("extra", ("e",), 600)])

    def test_disc_folders_removed_only_after_all_checks_pass(self):
        d = self.disc()
        result = convert_disc(d, copy=lambda p: (p.seconds, True))
        self.assertEqual(result["status"], "done")
        self.assertFalse(d.disc_dirs_present)
        self.assertEqual(result["files"], ["Example Film (2020).mkv",
                                           "extras/Example Film (2020) - extra 1.mkv"])

    def test_truncated_copy_keeps_the_disc(self):
        d = self.disc()
        result = convert_disc(d, copy=lambda p: (p.seconds / 2, True))
        self.assertEqual(result["status"], "failed")
        self.assertTrue(d.disc_dirs_present)
        self.assertEqual(d.outputs, [])

    def test_copy_without_video_keeps_the_disc(self):
        d = self.disc()
        self.assertEqual(convert_disc(d, copy=lambda p: (p.seconds, False))["status"], "failed")
        self.assertTrue(d.disc_dirs_present)

    def test_tolerance(self):
        self.assertTrue(output_ok(7200, 7203, True))
        self.assertTrue(output_ok(100, 104, True))      # at least 5 s slack on short titles
        self.assertFalse(output_ok(7200, 7000, True))


class PlanTidyTest(unittest.TestCase):
    def test_clear_main_video_is_renamed_and_rest_go_to_extras(self):
        plan = plan_tidy([("Day 1/x.mkv", 40 * GB), ("Day 1/y.mkv", 1 * GB)], "Concert")
        self.assertEqual(plan, [("Day 1/x.mkv", "Day 1/Day 1.mkv"), ("Day 1/y.mkv", "Day 1/extras/y.mkv")])

    def test_no_clear_main_video_is_left_alone(self):
        self.assertEqual(plan_tidy([("a.mkv", 9 * GB), ("b.mkv", 8 * GB)], "Concert"), [])

    def test_never_overwrites(self):
        files = [("x.mkv", 40 * GB), ("y.mkv", 1 * GB), ("extras/y.mkv", 1 * GB)]
        self.assertEqual(plan_tidy(files, "Concert"), [])

    def test_videos_already_in_extras_are_ignored(self):
        plan = plan_tidy([("x.mkv", 40 * GB), ("extras/a.mkv", 30 * GB)], "Concert")
        self.assertEqual(plan, [])  # one video outside extras/: nothing to decide


if __name__ == "__main__":
    unittest.main()
