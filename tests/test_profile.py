"""Profiles are just many single queries, so they get checked that way."""

from __future__ import annotations

import unittest

from interchange import engines
from interchange.profile import Band, Sample, bands, monotone, profile, widest
from interchange.timetable import Timetable

from .support import hand_written, random_timetable


class BandTests(unittest.TestCase):
    def test_uniform_samples_make_one_band(self):
        samples = [Sample(t, 9 * 3600) for t in range(0, 300, 60)]
        result = bands(samples)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[0].last, 240)

    def test_a_change_starts_a_new_band(self):
        samples = [Sample(0, 10), Sample(60, 10), Sample(120, 20)]
        result = bands(samples)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[1].arrival, 20)

    def test_unreachable_departures_group_together(self):
        samples = [Sample(0, None), Sample(60, None), Sample(120, 900)]
        result = bands(samples)
        self.assertEqual(len(result), 2)
        self.assertIsNone(result[0].arrival)

    def test_no_samples_no_bands(self):
        self.assertEqual(bands([]), [])

    def test_widest_ignores_bands_you_cannot_reach(self):
        result = [Band(0, 600, None), Band(700, 800, 3600)]
        self.assertEqual(widest(result).arrival, 3600)

    def test_widest_of_nothing(self):
        self.assertIsNone(widest([]))


class MonotoneTests(unittest.TestCase):
    def test_flat_is_monotone(self):
        self.assertTrue(monotone([Sample(0, 100), Sample(60, 100)]))

    def test_later_is_monotone(self):
        self.assertTrue(monotone([Sample(0, 100), Sample(60, 200)]))

    def test_earlier_is_a_bug(self):
        self.assertFalse(monotone([Sample(0, 200), Sample(60, 100)]))

    def test_unreachable_samples_are_skipped(self):
        self.assertTrue(monotone([Sample(0, None), Sample(60, None)]))


class ProfileTests(unittest.TestCase):
    def test_a_step_of_zero_is_refused(self):
        timetable = Timetable.from_dict(hand_written())
        with self.assertRaises(ValueError):
            profile(timetable, "A", "C", 8 * 3600, 9 * 3600, 0)

    def test_samples_count(self):
        timetable = Timetable.from_dict(hand_written())
        samples = profile(timetable, "A", "C", 8 * 3600, 8 * 3600 + 600, 60)
        self.assertEqual(len(samples), 11)

    def test_the_limit_truncates(self):
        timetable = Timetable.from_dict(hand_written())
        samples = profile(timetable, "A", "C", 8 * 3600, 9 * 3600, 60, limit=5)
        self.assertEqual(len(samples), 5)

    def test_each_sample_matches_a_single_query(self):
        timetable = Timetable.from_dict(random_timetable(21, stops=6, routes=3, trips=5))
        samples = profile(timetable, "S0", "S5", 7 * 3600, 8 * 3600, 300)
        for sample in samples:
            journey = engines.run("raptor", timetable, "S0", "S5", sample.departure).journey("S5")
            self.assertEqual(sample.arrival, journey.arrival if journey else None)

    def test_every_engine_agrees_on_the_profile(self):
        timetable = Timetable.from_dict(random_timetable(23, stops=6, routes=3, trips=5))
        answers = {
            name: [sample.arrival for sample in profile(timetable, "S0", "S5", 7 * 3600, 8 * 3600, 300, name)]
            for name in engines.ORDER
        }
        self.assertEqual(answers["dijkstra"], answers["csa"])
        self.assertEqual(answers["dijkstra"], answers["raptor"])

    def test_the_profile_is_monotone(self):
        timetable = Timetable.from_dict(random_timetable(25, stops=6, routes=4, trips=6))
        samples = profile(timetable, "S0", "S5", 6 * 3600, 10 * 3600, 120)
        self.assertTrue(monotone(samples))

    def test_bands_cover_every_sample(self):
        timetable = Timetable.from_dict(random_timetable(27, stops=6, routes=4, trips=6))
        step = 120
        samples = profile(timetable, "S0", "S5", 6 * 3600, 9 * 3600, step)
        covered = sum(band.width // step + 1 for band in bands(samples))
        self.assertEqual(covered, len(samples))


if __name__ == "__main__":
    unittest.main()
