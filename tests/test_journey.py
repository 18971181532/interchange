"""A journey is a claim. These tests are the cross-examination."""

from __future__ import annotations

import dataclasses
import unittest

from interchange import engines
from interchange.errors import TimetableError
from interchange.journey import Journey, Leg
from interchange.timetable import Timetable

from .support import hand_written


def two_rides() -> Timetable:
    return Timetable.from_dict(
        {
            "name": "two-rides",
            "min_transfer": 600,
            "stops": ["A", "B", "C"],
            "routes": [
                {"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                {"id": "R2", "stops": ["B", "C"], "trips": [["08:10", "08:20"], ["08:25", "08:35"]]},
            ],
        }
    )


class ValidJourneyTests(unittest.TestCase):
    def test_a_real_journey_passes(self):
        timetable = two_rides()
        journey = engines.run("raptor", timetable, "A", "C", 8 * 3600).journey("C")
        self.assertIsNotNone(journey)
        self.assertEqual(journey.validate(timetable), [])
        self.assertEqual(journey.rides, 2)
        self.assertEqual(journey.transfers, 1)

    def test_json_round_trip_still_validates(self):
        timetable = Timetable.from_dict(hand_written())
        journey = engines.run("csa", timetable, "A", "C", 8 * 3600).journey("C")
        again = Journey.from_dict(journey.to_dict())
        self.assertEqual(again, journey)
        self.assertEqual(again.validate(timetable), [])

    def test_the_dict_shape_is_stable(self):
        timetable = two_rides()
        journey = engines.run("raptor", timetable, "A", "C", 8 * 3600).journey("C")
        payload = journey.to_dict()
        self.assertEqual(payload["origin"], "A")
        self.assertEqual(payload["destination"], "C")
        self.assertEqual(payload["departure"], "08:00")
        self.assertEqual(len(payload["legs"]), 2)
        self.assertEqual(payload["legs"][0]["route"], "R1")
        self.assertEqual(payload["legs"][0]["trip"], 0)


class TamperingTests(unittest.TestCase):
    def setUp(self):
        self.timetable = two_rides()
        self.journey = engines.run("raptor", self.timetable, "A", "C", 8 * 3600).journey("C")

    def test_a_ride_at_the_wrong_time_is_caught(self):
        legs = list(self.journey.legs)
        legs[0] = dataclasses.replace(legs[0], departure=legs[0].departure + 60)
        broken = dataclasses.replace(self.journey, legs=tuple(legs))
        problems = broken.validate(self.timetable)
        self.assertTrue(any("timetable disagrees" in problem for problem in problems), problems)

    def test_a_disconnected_leg_is_caught(self):
        legs = list(self.journey.legs)
        legs[1] = dataclasses.replace(legs[1], source="A")
        broken = dataclasses.replace(self.journey, legs=tuple(legs))
        problems = broken.validate(self.timetable)
        self.assertTrue(any("starts at" in problem for problem in problems), problems)

    def test_boarding_too_soon_is_caught(self):
        legs = [
            Leg("ride", "A", "B", 8 * 3600, 8 * 3600 + 600, "R1", 0),
            Leg("ride", "B", "C", 8 * 3600 + 600, 8 * 3600 + 1200, "R2", 0),
        ]
        forged = Journey("A", "C", 8 * 3600, 8 * 3600 + 1200, tuple(legs))
        problems = forged.validate(self.timetable)
        self.assertTrue(any("minimum transfer" in problem for problem in problems), problems)

    def test_a_walk_that_does_not_exist_is_caught(self):
        timetable = Timetable.from_dict(hand_written())
        forged = Journey(
            "A",
            "C",
            8 * 3600,
            8 * 3600 + 120,
            (Leg("walk", "A", "C", 8 * 3600, 8 * 3600 + 120),),
        )
        problems = forged.validate(timetable)
        self.assertTrue(any("no footpath matches" in problem for problem in problems), problems)

    def test_a_walk_of_the_wrong_length_is_caught(self):
        timetable = Timetable.from_dict(hand_written())
        forged = Journey(
            "B",
            "C",
            8 * 3600,
            8 * 3600 + 90,
            (Leg("walk", "B", "C", 8 * 3600, 8 * 3600 + 90),),
        )
        problems = forged.validate(timetable)
        self.assertTrue(problems)

    def test_an_unknown_route_is_caught(self):
        forged = Journey(
            "A",
            "C",
            8 * 3600,
            8 * 3600 + 600,
            (Leg("ride", "A", "C", 8 * 3600, 8 * 3600 + 600, "R9", 0),),
        )
        problems = forged.validate(self.timetable)
        self.assertTrue(any("unknown route" in problem for problem in problems), problems)

    def test_a_missing_trip_number_is_caught(self):
        forged = Journey(
            "A",
            "C",
            8 * 3600,
            8 * 3600 + 600,
            (Leg("ride", "A", "C", 8 * 3600, 8 * 3600 + 600, "R1", None),),
        )
        problems = forged.validate(self.timetable)
        self.assertTrue(any("without naming" in problem for problem in problems), problems)

    def test_a_trip_that_does_not_exist_is_caught(self):
        forged = Journey(
            "A",
            "B",
            8 * 3600,
            8 * 3600 + 600,
            (Leg("ride", "A", "B", 8 * 3600, 8 * 3600 + 600, "R1", 7),),
        )
        problems = forged.validate(self.timetable)
        self.assertTrue(any("which has" in problem for problem in problems), problems)

    def test_an_unknown_leg_kind_is_caught(self):
        forged = Journey(
            "A", "B", 8 * 3600, 8 * 3600, (Leg("teleport", "A", "B", 8 * 3600, 8 * 3600),)
        )
        problems = forged.validate(self.timetable)
        self.assertTrue(any("unknown kind" in problem for problem in problems), problems)

    def test_arriving_before_departing_is_caught(self):
        forged = Journey(
            "A", "B", 8 * 3600, 8 * 3600 - 60, (Leg("walk", "A", "B", 8 * 3600, 8 * 3600 - 60),)
        )
        problems = forged.validate(self.timetable)
        self.assertTrue(any("arrives before it departs" in problem for problem in problems), problems)

    def test_legs_that_go_backwards_in_time_are_caught(self):
        legs = (
            Leg("walk", "A", "B", 8 * 3600, 8 * 3600 + 120),
            Leg("ride", "B", "C", 8 * 3600, 8 * 3600 + 600, "R2", 0),
        )
        forged = Journey("A", "C", 8 * 3600, 8 * 3600 + 600, legs)
        problems = forged.validate(self.timetable)
        self.assertTrue(any("departs before leg 1 arrives" in problem for problem in problems), problems)

    def test_the_wrong_origin_is_caught(self):
        forged = dataclasses.replace(self.journey, origin="B")
        problems = forged.validate(self.timetable)
        self.assertTrue(any("claims origin" in problem for problem in problems), problems)

    def test_the_wrong_arrival_is_caught(self):
        forged = dataclasses.replace(self.journey, arrival=self.journey.arrival + 60)
        problems = forged.validate(self.timetable)
        self.assertTrue(any("does not match the last leg" in problem for problem in problems), problems)


class MalformedJourneyTests(unittest.TestCase):
    def test_a_missing_field_is_named(self):
        with self.assertRaises(TimetableError) as caught:
            Journey.from_dict({"destination": "C", "departure": "08:00", "arrival": "08:20"})
        self.assertIn("origin", str(caught.exception))

    def test_legs_must_be_a_list(self):
        with self.assertRaises(TimetableError):
            Journey.from_dict(
                {"origin": "A", "destination": "B", "departure": "08:00", "arrival": "08:10", "legs": {}}
            )

    def test_a_leg_must_be_an_object(self):
        with self.assertRaises(TimetableError):
            Journey.from_dict(
                {"origin": "A", "destination": "B", "departure": "08:00", "arrival": "08:10", "legs": ["nope"]}
            )

    def test_a_bad_time_is_a_timetable_error(self):
        with self.assertRaises(TimetableError):
            Journey.from_dict(
                {"origin": "A", "destination": "B", "departure": "eight", "arrival": "08:10"}
            )


class EmptyJourneyTests(unittest.TestCase):
    def setUp(self):
        self.timetable = Timetable.from_dict(hand_written())

    def test_staying_put_is_fine(self):
        journey = Journey("A", "A", 8 * 3600, 8 * 3600)
        self.assertEqual(journey.validate(self.timetable), [])

    def test_moving_without_legs_is_not(self):
        journey = Journey("A", "B", 8 * 3600, 8 * 3600)
        problems = journey.validate(self.timetable)
        self.assertTrue(any("no legs" in problem for problem in problems), problems)

    def test_taking_time_without_legs_is_not(self):
        journey = Journey("A", "A", 8 * 3600, 8 * 3600 + 60)
        problems = journey.validate(self.timetable)
        self.assertTrue(any("cannot take time" in problem for problem in problems), problems)


if __name__ == "__main__":
    unittest.main()
