"""Rendering: columns line up, and the SVG is actually SVG."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ElementTree

from interchange import engines
from interchange.ink import Ink
from interchange.profile import Sample
from interchange.render import comparison, itinerary, spark, svg_profile, table, width
from interchange.timetable import Timetable

from .support import hand_written


class WidthTests(unittest.TestCase):
    def test_ascii_is_one_column(self):
        self.assertEqual(width("abc"), 3)

    def test_wide_characters_are_two(self):
        self.assertEqual(width("北京"), 4)

    def test_mixed(self):
        self.assertEqual(width("A北B"), 4)

    def test_empty(self):
        self.assertEqual(width(""), 0)


class TableTests(unittest.TestCase):
    def test_header_and_rule_agree_on_width(self):
        lines = table(["engine", "takes"], [["raptor", "4 min"]])
        self.assertEqual(width(lines[0]), width(lines[1]))

    def test_second_column_starts_at_the_same_place_in_every_line(self):
        lines = table(["engine", "takes"], [["raptor", "4 min"], ["dijkstra", "12 min"]])
        expected = lines[0].index("takes")
        self.assertEqual(lines[2].index("4 min"), expected)
        self.assertEqual(lines[3].index("12 min"), expected)

    def test_wide_cells_are_counted_as_two_columns(self):
        lines = table(["city", "count"], [["北京", "7"], ["A", "42"]])
        # "北京" is four columns wide and exactly fills the first column, so both
        # rows start their second column at the same display offset.
        expected = width(lines[0][: lines[0].index("count")])
        self.assertEqual(width(lines[2][: lines[2].index("7")]), expected)
        self.assertEqual(width(lines[3][: lines[3].index("42")]), expected)

    def test_right_alignment_pushes_the_cell_right(self):
        lines = table(["n"], [["1"], ["100"]], ["right"])
        self.assertEqual(lines[2], "    1")

    def test_rows_can_differ_in_length(self):
        lines = table(["a", "b"], [["1", "2"], ["3"]])
        self.assertEqual(len(lines), 4)


class ItineraryTests(unittest.TestCase):
    def setUp(self):
        self.timetable = Timetable.from_dict(hand_written())
        self.journey = engines.run("raptor", self.timetable, "A", "C", 8 * 3600).journey("C")

    def test_names_every_leg(self):
        text = "\n".join(itinerary(self.journey))
        self.assertIn("R1", text)
        self.assertIn("→", text)

    def test_counts_rides(self):
        text = "\n".join(itinerary(self.journey, Ink(False)))
        self.assertIn("ride", text)

    def test_colour_off_by_default(self):
        text = "\n".join(itinerary(self.journey))
        self.assertNotIn("\033", text)


class ComparisonTests(unittest.TestCase):
    def test_reports_the_saving(self):
        rows = [
            {"engine": "dijkstra", "arrival": 3600, "labels": 100, "scanned": 1000, "walks": 2},
            {"engine": "raptor", "arrival": 3600, "labels": 10, "scanned": 10, "walks": 2},
        ]
        text = "\n".join(comparison(rows, 5, 5))
        self.assertIn("100×", text)
        self.assertIn("agree on 5 of 5", text)

    def test_no_division_by_zero(self):
        rows = [{"engine": "raptor", "arrival": None, "labels": 0, "scanned": 0, "walks": 0}]
        text = "\n".join(comparison(rows, 0, 0))
        self.assertIn("raptor", text)


class SparkTests(unittest.TestCase):
    def test_one_cell_per_sample(self):
        samples = [Sample(0, 100), Sample(60, 100), Sample(120, 200)]
        line = spark(samples)
        self.assertEqual(len(line.strip().split("  ")[0]), 3)

    def test_unreachable_shows_as_a_dot(self):
        self.assertIn("·", spark([Sample(0, None)]))

    def test_nothing_reachable(self):
        self.assertIn("no service", spark([Sample(0, None)]))


class SvgTests(unittest.TestCase):
    def test_parses_as_xml(self):
        samples = [Sample(t, 3600 + (t // 60) * 30) for t in range(0, 600, 60)]
        document = svg_profile(samples, "A → B")
        root = ElementTree.fromstring(document)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

    def test_has_a_title(self):
        samples = [Sample(t, 3600) for t in range(0, 300, 60)]
        self.assertIn("<title", svg_profile(samples, "A → B"))

    def test_no_nan_leaks_into_the_path(self):
        samples = [Sample(t, 3600) for t in range(0, 300, 60)]
        document = svg_profile(samples, "flat")
        self.assertNotIn("NaN", document)
        self.assertNotIn("nan", document.replace("NaN", ""))

    def test_refuses_a_profile_with_no_service(self):
        with self.assertRaises(ValueError):
            svg_profile([Sample(0, None), Sample(60, None)], "empty")

    def test_escapes_the_title(self):
        samples = [Sample(t, 3600) for t in range(0, 120, 60)]
        self.assertIn("&lt;A&gt;", svg_profile(samples, "<A>"))


if __name__ == "__main__":
    unittest.main()
