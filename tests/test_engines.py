"""The engines on their own: limits, edges, and the empty answer."""

from __future__ import annotations

import unittest

from interchange import engines
from interchange.errors import InterchangeError
from interchange.timetable import Timetable

from .support import hand_written, random_timetable

ISOLATED = {
    "name": "island",
    "stops": ["A", "B", "Z"],
    "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
}


class AgreementTests(unittest.TestCase):
    def test_all_three_agree_on_the_paper_city(self):
        timetable = Timetable.from_dict(hand_written())
        for origin in timetable.stop_order:
            for destination in timetable.stop_order:
                for departure in (8 * 3600, 8 * 3600 + 25 * 60, 9 * 3600):
                    tables = {
                        name: engines.run(name, timetable, origin, destination, departure).earliest()
                        for name in engines.ORDER
                    }
                    self.assertEqual(
                        tables["dijkstra"], tables["csa"], f"{origin}→{destination} at {departure}"
                    )
                    self.assertEqual(
                        tables["dijkstra"], tables["raptor"], f"{origin}→{destination} at {departure}"
                    )

    def test_all_three_agree_with_a_transfer_limit(self):
        timetable = Timetable.from_dict(random_timetable(11, stops=6, routes=3, trips=5))
        for limit in (1, 2, 3):
            for origin in timetable.stop_order:
                for destination in timetable.stop_order:
                    tables = {
                        name: engines.run(name, timetable, origin, destination, 8 * 3600, limit).earliest()
                        for name in engines.ORDER
                    }
                    self.assertEqual(tables["dijkstra"], tables["csa"])
                    self.assertEqual(tables["dijkstra"], tables["raptor"])

    def test_the_engines_agree_at_every_stop_of_a_random_city(self):
        timetable = Timetable.from_dict(random_timetable(4, stops=6, routes=4, trips=5))
        origin = timetable.stop_order[0]
        destination = timetable.stop_order[-1]
        tables = {
            name: engines.run(name, timetable, origin, destination, 8 * 3600).earliest()
            for name in engines.ORDER
        }
        self.assertEqual(set(tables["raptor"]), set(tables["dijkstra"]))
        self.assertEqual(tables["csa"], tables["dijkstra"])


class JourneyShapeTests(unittest.TestCase):
    def setUp(self):
        self.timetable = Timetable.from_dict(hand_written())

    def test_staying_put_takes_no_legs(self):
        search = engines.run("raptor", self.timetable, "A", "A", 8 * 3600)
        journey = search.journey("A")
        self.assertIsNotNone(journey)
        self.assertEqual(journey.legs, ())
        self.assertEqual(journey.arrival, 8 * 3600)

    def test_unreachable_is_none(self):
        timetable = Timetable.from_dict(ISOLATED)
        for name in engines.ORDER:
            search = engines.run(name, timetable, "A", "Z", 8 * 3600)
            self.assertIsNone(search.journey("Z"))
            self.assertNotIn("Z", search.earliest())

    def test_every_journey_of_every_engine_validates(self):
        timetable = Timetable.from_dict(random_timetable(9, stops=6, routes=4, trips=5))
        for name in engines.ORDER:
            for origin in timetable.stop_order:
                for destination in timetable.stop_order:
                    journey = engines.run(name, timetable, origin, destination, 8 * 3600).journey(destination)
                    if journey is None:
                        continue
                    self.assertEqual(journey.validate(timetable), [], f"{name} {origin}→{destination}")

    def test_the_first_ride_is_not_a_transfer(self):
        timetable = Timetable.from_dict(
            {
                "name": "no-transfer-needed",
                "min_transfer": 600,
                "stops": ["A", "B"],
                "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
            }
        )
        for name in engines.ORDER:
            journey = engines.run(name, timetable, "A", "B", 8 * 3600).journey("B")
            self.assertIsNotNone(journey)
            self.assertEqual(journey.arrival, 8 * 3600 + 10 * 60)
            self.assertEqual(journey.validate(timetable), [])

    def test_riding_through_a_stop_is_not_a_transfer(self):
        timetable = Timetable.from_dict(
            {
                "name": "through",
                "min_transfer": 900,
                "stops": ["A", "B", "C"],
                "routes": [{"id": "R1", "stops": ["A", "B", "C"], "trips": [["08:00", "08:10/08:11", "08:20"]]}],
            }
        )
        for name in engines.ORDER:
            journey = engines.run(name, timetable, "A", "C", 8 * 3600).journey("C")
            self.assertEqual(journey.arrival, 8 * 3600 + 20 * 60, name)
            self.assertEqual(journey.rides, 1, name)


class LimitTests(unittest.TestCase):
    def setUp(self):
        self.timetable = Timetable.from_dict(random_timetable(13, stops=6, routes=3, trips=5))

    def test_no_label_exceeds_the_ride_limit(self):
        for name in engines.ORDER:
            search = engines.run(name, self.timetable, "S0", "S5", 8 * 3600, 2)
            for (stop, rides) in search.labels:
                self.assertLessEqual(rides, 2, f"{name} invented a {rides}-ride label")

    def test_more_changes_never_arrive_later(self):
        origin, destination = "S0", "S5"
        arrivals = []
        for limit in (1, 2, 3, 4):
            journey = engines.run("raptor", self.timetable, origin, destination, 8 * 3600, limit).journey(destination)
            arrivals.append(journey.arrival if journey else None)
        for previous, current in zip(arrivals, arrivals[1:]):
            if previous is not None:
                self.assertIsNotNone(current)
                self.assertLessEqual(current, previous)

    def test_raptor_uses_at_most_one_round_per_ride(self):
        search = engines.run("raptor", self.timetable, "S0", "S5", 8 * 3600, 3)
        self.assertLessEqual(search.stats["rounds"], 3)

    def test_zero_ride_limit_means_no_rides(self):
        timetable = Timetable.from_dict(hand_written())
        for name in engines.ORDER:
            search = engines.run(name, timetable, "A", "C", 8 * 3600, 0)
            journey = search.journey("C")
            self.assertTrue(journey is None or journey.rides == 0)


class PlumbingTests(unittest.TestCase):
    def test_unknown_engine_says_what_exists(self):
        timetable = Timetable.from_dict(hand_written())
        with self.assertRaises(InterchangeError) as caught:
            engines.run("astar", timetable, "A", "B", 8 * 3600)
        self.assertIn("raptor", str(caught.exception))

    def test_describe_counts_what_happened(self):
        timetable = Timetable.from_dict(hand_written())
        search = engines.run("csa", timetable, "A", "C", 8 * 3600)
        described = search.describe()
        self.assertIn("csa:", described)
        self.assertIn("connections scanned", described)

    def test_dijkstra_does_more_work_than_raptor(self):
        from interchange import synth

        timetable = Timetable.from_dict(synth.build(stops=12, lines=4, seed=17, headway=600))
        slow = engines.run("dijkstra", timetable, "A1", "D3", 8 * 3600)
        quick = engines.run("raptor", timetable, "A1", "D3", 8 * 3600)
        self.assertGreater(slow.stats["scanned"], quick.stats["scanned"])


if __name__ == "__main__":
    unittest.main()
