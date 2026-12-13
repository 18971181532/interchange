"""Tests for the one module everything else believes."""

from __future__ import annotations

import unittest

from interchange.errors import TimetableError
from interchange.timeutil import format_span, format_time, parse_time


class ParseTimeTests(unittest.TestCase):
    def test_reads_hour_and_minute(self):
        self.assertEqual(parse_time("08:05"), 8 * 3600 + 5 * 60)

    def test_reads_seconds(self):
        self.assertEqual(parse_time("08:05:07"), 8 * 3600 + 5 * 60 + 7)

    def test_midnight_is_zero(self):
        self.assertEqual(parse_time("00:00"), 0)

    def test_past_midnight_is_allowed(self):
        self.assertEqual(parse_time("25:00"), 25 * 3600)

    def test_rejects_one_field(self):
        with self.assertRaises(TimetableError):
            parse_time("0805")

    def test_rejects_four_fields(self):
        with self.assertRaises(TimetableError):
            parse_time("08:05:07:09")

    def test_rejects_words(self):
        with self.assertRaises(TimetableError):
            parse_time("eight")

    def test_rejects_minute_out_of_range(self):
        with self.assertRaises(TimetableError):
            parse_time("08:60")

    def test_rejects_negative(self):
        with self.assertRaises(TimetableError):
            parse_time("-08:00")

    def test_rejects_absurd_hour(self):
        with self.assertRaises(TimetableError):
            parse_time("40:00")

    def test_mentions_the_place_in_errors(self):
        with self.assertRaises(TimetableError) as caught:
            parse_time("nope", "route R1")
        self.assertIn("route R1", str(caught.exception))


class FormatTimeTests(unittest.TestCase):
    def test_drops_empty_seconds(self):
        self.assertEqual(format_time(8 * 3600 + 5 * 60), "08:05")

    def test_keeps_seconds_when_present(self):
        self.assertEqual(format_time(8 * 3600 + 5 * 60 + 7), "08:05:07")

    def test_pads_single_digit_hours(self):
        self.assertEqual(format_time(6 * 3600), "06:00")

    def test_formats_negative_clock(self):
        self.assertEqual(format_time(-60), "-00:01")

    def test_round_trips_through_parse(self):
        for seconds in (0, 59, 3600, 8 * 3600 + 59 * 60 + 59, 30 * 3600):
            self.assertEqual(parse_time(format_time(seconds)), seconds)


class SpanTests(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(format_span(45), "45 s")

    def test_minutes(self):
        self.assertEqual(format_span(4 * 60), "4 min")

    def test_minutes_and_seconds(self):
        self.assertEqual(format_span(4 * 60 + 5), "4 min 5 s")

    def test_hours(self):
        self.assertEqual(format_span(2 * 3600), "2 h")

    def test_hours_and_minutes(self):
        self.assertEqual(format_span(3600 + 12 * 60), "1 h 12 min")


if __name__ == "__main__":
    unittest.main()
