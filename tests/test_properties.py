"""The property that matters: three engines, random timetables, one answer.

Every seed here builds a timetable from random stops, routes, trips and
footpaths. Then every ordered pair of stops is queried at two different times.
If any engine ever disagrees with any other, this file says where.
"""

from __future__ import annotations

import unittest

from interchange import engines
from interchange.profile import bands, monotone, profile
from interchange.timetable import Timetable

from .support import random_timetable

SEEDS = range(12)


def cities():
    for seed in SEEDS:
        yield seed, Timetable.from_dict(random_timetable(seed, stops=5, routes=3, trips=4))


class AgreementTests(unittest.TestCase):
    def test_every_seed_agrees_everywhere(self):
        for seed, timetable in cities():
            for origin in timetable.stop_order:
                for destination in timetable.stop_order:
                    for departure in (7 * 3600, 11 * 3600):
                        tables = {
                            name: engines.run(name, timetable, origin, destination, departure).earliest()
                            for name in engines.ORDER
                        }
                        with self.subTest(seed=seed, origin=origin, destination=destination, at=departure):
                            self.assertEqual(tables["dijkstra"], tables["csa"])
                            self.assertEqual(tables["dijkstra"], tables["raptor"])

    def test_every_seed_agrees_with_a_transfer_limit(self):
        for seed, timetable in cities():
            for limit in (1, 2):
                for origin in timetable.stop_order:
                    destination = timetable.stop_order[-1]
                    tables = {
                        name: engines.run(name, timetable, origin, destination, 8 * 3600, limit).earliest()
                        for name in engines.ORDER
                    }
                    with self.subTest(seed=seed, limit=limit, origin=origin):
                        self.assertEqual(tables["dijkstra"], tables["csa"])
                        self.assertEqual(tables["dijkstra"], tables["raptor"])

    def test_arrival_never_improves_with_fewer_rides(self):
        for seed, timetable in cities():
            origin, destination = timetable.stop_order[0], timetable.stop_order[-1]
            answers = []
            for limit in range(0, len(timetable.stops) + 1):
                journey = engines.run("raptor", timetable, origin, destination, 8 * 3600, limit).journey(destination)
                answers.append(journey.arrival if journey else None)
            for previous, current in zip(answers, answers[1:]):
                if previous is not None:
                    self.assertIsNotNone(current, f"seed {seed}: more rides made it worse")
                    self.assertLessEqual(current, previous, f"seed {seed}")


class JourneyTests(unittest.TestCase):
    def test_every_journey_from_every_engine_validates(self):
        for seed, timetable in cities():
            for name in engines.ORDER:
                for origin in timetable.stop_order:
                    for destination in timetable.stop_order:
                        journey = engines.run(name, timetable, origin, destination, 8 * 3600).journey(destination)
                        if journey is None:
                            continue
                        with self.subTest(seed=seed, engine=name, origin=origin, destination=destination):
                            self.assertEqual(journey.validate(timetable), [])

    def test_a_journey_arrives_when_the_engine_says_it_does(self):
        for seed, timetable in cities():
            for name in engines.ORDER:
                search = engines.run(name, timetable, timetable.stop_order[0], timetable.stop_order[-1], 8 * 3600)
                journey = search.journey(timetable.stop_order[-1])
                if journey is None:
                    continue
                self.assertEqual(journey.arrival, search.earliest()[timetable.stop_order[-1]])


class ProfileTests(unittest.TestCase):
    def test_profiles_are_monotone_and_partition_their_samples(self):
        for seed, timetable in cities():
            samples = profile(timetable, timetable.stop_order[0], timetable.stop_order[-1], 6 * 3600, 12 * 3600, 600)
            with self.subTest(seed=seed):
                self.assertTrue(monotone(samples))
                covered = sum(band.width // 600 + 1 for band in bands(samples))
                self.assertEqual(covered, len(samples))


class CountTests(unittest.TestCase):
    def test_raptor_never_scans_more_than_the_whole_timetable_per_round(self):
        for seed, timetable in cities():
            search = engines.run("raptor", timetable, timetable.stop_order[0], timetable.stop_order[-1], 8 * 3600)
            rounds = max(1, search.stats["rounds"])
            self.assertLessEqual(search.stats["scanned"], rounds * len(timetable.connections) + 1)

    def test_dijkstra_states_are_bounded(self):
        for seed, timetable in cities():
            limit = 3
            search = engines.run("dijkstra", timetable, timetable.stop_order[0], timetable.stop_order[-1], 8 * 3600, limit)
            self.assertLessEqual(len(search.labels), len(timetable.stops) * (limit + 1))


if __name__ == "__main__":
    unittest.main()
