"""The timetable is the only source of truth, so it gets the most scepticism."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from interchange.errors import TimetableError
from interchange.timetable import Timetable

from .support import hand_written


def build(**overrides):
    data = hand_written()
    data.update(overrides)
    return Timetable.from_dict(data)


class ShapeTests(unittest.TestCase):
    def setUp(self):
        self.timetable = build()

    def test_counts_the_rides_not_the_hops(self):
        # R1 has 3 stops, so each of its 2 trips offers 3 rides; R2 offers 3 more.
        self.assertEqual(len(self.timetable.connections), 9)

    def test_connections_are_in_departure_order(self):
        departures = [connection.departure for connection in self.timetable.connections]
        self.assertEqual(departures, sorted(departures))

    def test_every_ride_goes_forwards_along_its_route(self):
        for connection in self.timetable.connections:
            self.assertLess(connection.board_segment, connection.alight_segment)
            self.assertLess(connection.departure, connection.arrival)

    def test_boardings_are_indexed_by_stop(self):
        for stop, indexes in self.timetable.boardings.items():
            for index in indexes:
                self.assertEqual(self.timetable.connections[index].board, stop)

    def test_walks_are_indexed_by_source(self):
        self.assertEqual(self.timetable.walks["B"], (("C", 120),))
        self.assertEqual(self.timetable.walks["A"], ())

    def test_calls_record_every_route_that_stops_somewhere(self):
        self.assertIn(("R1", 0), self.timetable.calls_at["A"])
        self.assertIn(("R2", 2), self.timetable.calls_at["A"])

    def test_stats_add_up(self):
        stats = self.timetable.stats()
        self.assertEqual(stats["stops"], 3)
        self.assertEqual(stats["routes"], 2)
        self.assertEqual(stats["trips"], 3)
        self.assertEqual(stats["connections"], 9)

    def test_connection_lookup(self):
        ride = self.timetable.connection("R1", 1, 0, 2)
        self.assertEqual((ride.board, ride.alight), ("A", "C"))
        self.assertEqual((ride.departure, ride.arrival), (8 * 3600 + 30 * 60, 8 * 3600 + 41 * 60))


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.timetable = build()

    def test_earliest_trip_finds_the_next_one(self):
        self.assertEqual(self.timetable.earliest_trip("R1", 0, 8 * 3600), 0)
        self.assertEqual(self.timetable.earliest_trip("R1", 0, 8 * 3600 + 60), 1)

    def test_earliest_trip_runs_out(self):
        self.assertIsNone(self.timetable.earliest_trip("R1", 0, 23 * 3600))

    def test_earliest_trip_on_an_unknown_route(self):
        self.assertIsNone(self.timetable.earliest_trip("nope", 0, 0))

    def test_find_stop_by_id(self):
        self.assertEqual(self.timetable.find_stop("A"), "A")

    def test_find_stop_by_name(self):
        self.assertEqual(self.timetable.find_stop("charlie"), "C")

    def test_find_stop_by_prefix(self):
        self.assertEqual(self.timetable.find_stop("Brav"), "B")

    def test_find_stop_complains_when_nothing_matches(self):
        with self.assertRaises(TimetableError):
            self.timetable.find_stop("Zulu")

    def test_find_stop_refuses_an_ambiguous_name(self):
        timetable = Timetable.from_dict(
            {
                "stops": [{"id": "A1", "name": "Alpha"}, {"id": "A2", "name": "Alpine"}, {"id": "B1", "name": "Beta"}],
                "routes": [{"id": "R1", "stops": ["A1", "B1"], "trips": [["08:00", "08:10"]]}],
            }
        )
        with self.assertRaises(TimetableError) as caught:
            timetable.find_stop("Al")
        self.assertIn("ambiguous", str(caught.exception))


class ValidationTests(unittest.TestCase):
    def assert_rejected(self, data, needle):
        with self.assertRaises(TimetableError) as caught:
            Timetable.from_dict(data)
        self.assertIn(needle, str(caught.exception))

    def test_needs_stops(self):
        self.assert_rejected({"stops": [], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]}, "non-empty list")

    def test_needs_routes(self):
        self.assert_rejected({"stops": ["A"], "routes": []}, "non-empty list")

    def test_route_must_call_at_known_stops(self):
        self.assert_rejected({"stops": ["A"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]}, "unknown stop")

    def test_route_needs_two_stops(self):
        self.assert_rejected({"stops": ["A"], "routes": [{"id": "R", "stops": ["A"], "trips": [["08:00"]]}]}, "at least two")

    def test_route_needs_trips(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": []}]}, "non-empty list")

    def test_trip_needs_one_time_per_stop(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00"]]}]}, "times for")

    def test_first_stop_cannot_dwell(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00/08:01", "08:10"]]}]}, "first stop")

    def test_last_stop_cannot_dwell(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10/08:11"]]}]}, "last stop")

    def test_trip_must_move_forwards(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:10", "08:00"]]}]}, "reaches")

    def test_duplicate_stop_ids(self):
        self.assert_rejected({"stops": ["A", "A"], "routes": [{"id": "R", "stops": ["A", "A"], "trips": [["08:00", "08:10"]]}]}, "duplicate stop")

    def test_duplicate_route_ids(self):
        self.assert_rejected(
            {
                "stops": ["A", "B"],
                "routes": [
                    {"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]},
                    {"id": "R", "stops": ["A", "B"], "trips": [["09:00", "09:10"]]},
                ],
            },
            "duplicate route",
        )

    def test_consecutive_same_stop(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "A"], "trips": [["08:00", "08:10"]]}]}, "twice in a row")

    def test_footpath_needs_known_stops(self):
        self.assert_rejected({"stops": ["A", "B"], "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}], "footpaths": [{"source": "A", "target": "Z", "seconds": 60}]}, "unknown stop")

    def test_footpath_must_take_time(self):
        self.assert_rejected(
            {
                "stops": ["A", "B"],
                "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
                "footpaths": [{"source": "A", "target": "B", "seconds": 0}],
            },
            "positive",
        )

    def test_footpath_cannot_loop(self):
        self.assert_rejected(
            {
                "stops": ["A", "B"],
                "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
                "footpaths": [{"source": "A", "target": "A", "seconds": 60}],
            },
            "same stop",
        )

    def test_negative_transfer(self):
        self.assert_rejected(
            {"stops": ["A", "B"], "min_transfer": -1, "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}]},
            "negative",
        )

    def test_transfer_must_be_whole_seconds(self):
        with self.assertRaises(TimetableError) as caught:
            Timetable.from_dict(
                {
                    "stops": ["A", "B"],
                    "min_transfer": "02:30",
                    "routes": [{"id": "R", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
                }
            )
        self.assertIn("whole number of seconds", str(caught.exception))

    def test_overtaking_is_rejected(self):
        self.assert_rejected(
            {
                "stops": ["A", "B"],
                "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:40"], ["08:05", "08:20"]]}],
            },
            "overtakes",
        )

    def test_trips_are_sorted_on_load(self):
        timetable = build(
            routes=[{"id": "R1", "stops": ["A", "B"], "trips": [["09:00", "09:10"], ["08:00", "08:10"]]}]
        )
        self.assertEqual(timetable.routes["R1"].trips[0].start, 8 * 3600)


class LoadingTests(unittest.TestCase):
    def test_load_from_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.json"
            path.write_text(json.dumps(hand_written()), encoding="utf-8")
            timetable = Timetable.load(path)
        self.assertEqual(timetable.name, "paper")

    def test_missing_file_says_so(self):
        with self.assertRaises(TimetableError) as caught:
            Timetable.load(Path("nowhere-at-all.json"))
        self.assertIn("cannot read", str(caught.exception))

    def test_broken_json_says_where(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.json"
            path.write_text("{\"stops\": ", encoding="utf-8")
            with self.assertRaises(TimetableError) as caught:
                Timetable.load(path)
        self.assertIn("not valid JSON", str(caught.exception))

    def test_a_list_is_not_a_timetable(self):
        with self.assertRaises(TimetableError):
            Timetable.from_dict([])


if __name__ == "__main__":
    unittest.main()
