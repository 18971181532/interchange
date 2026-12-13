"""The command line: seven verbs, four exit codes, one round trip."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from interchange import synth
from interchange.cli import EXIT_BAD_INPUT, EXIT_DISAGREE, EXIT_OK, EXIT_UNREACHABLE, main

ISLAND = {
    "name": "island",
    "stops": ["A", "B", "Z"],
    "routes": [{"id": "R1", "stops": ["A", "B"], "trips": [["08:00", "08:10"]]}],
}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.city = Path(self.folder.name) / "city.json"
        self.city.write_text(json.dumps(synth.build(stops=9, lines=3, seed=4, headway=600)), encoding="utf-8")
        self.island = Path(self.folder.name) / "island.json"
        self.island.write_text(json.dumps(ISLAND), encoding="utf-8")


class EncodingTests(unittest.TestCase):
    def test_a_narrow_stream_does_not_crash_the_report(self):
        """Windows consoles default to a code page without an arrow in it."""
        buffer = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(io.StringIO()):
            code = main(
                [
                    "--no-color",
                    "route",
                    str(Path(__file__).resolve().parent.parent / "examples" / "island.json"),
                    "A",
                    "D",
                    "--at",
                    "07:00",
                ]
            )
        buffer.flush()
        self.assertEqual(code, EXIT_OK)
        self.assertIn(b"A", buffer.buffer.getvalue())


class VersionTests(unittest.TestCase):
    def test_version_verb(self):
        code, out, _ = run("version")
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(out.startswith("interchange "))

    def test_version_flag(self):
        code, out, _ = run("--version")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("interchange", out)

    def test_no_verb_is_bad_input(self):
        code, _, err = run()
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("usage", err.lower())


class RouteTests(Fixture):
    def test_a_journey_is_found(self):
        code, out, _ = run("route", str(self.city), "A1", "C3", "--at", "08:00")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("arrive", out)

    def test_json_output_parses(self):
        code, out, _ = run("route", str(self.city), "A1", "C3", "--json")
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertIsNotNone(payload["journey"])
        self.assertEqual(payload["query"]["origin"], "A1")

    def test_an_unreachable_stop_is_exit_one(self):
        code, out, _ = run("route", str(self.island), "A", "Z")
        self.assertEqual(code, EXIT_UNREACHABLE)
        self.assertIn("no journey", out)

    def test_every_engine_can_answer(self):
        for engine in ("dijkstra", "csa", "raptor"):
            code, _, _ = run("route", str(self.city), "A1", "C3", "--engine", engine)
            self.assertEqual(code, EXIT_OK, engine)

    def test_stop_names_are_resolved(self):
        code, out, _ = run("route", str(self.city), "a1", "c3")
        self.assertEqual(code, EXIT_OK)

    def test_a_missing_timetable_is_exit_three(self):
        code, _, err = run("route", "nowhere.json", "A", "B")
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("cannot read", err)

    def test_an_unknown_stop_is_exit_three(self):
        code, _, err = run("route", str(self.city), "A1", "Nowhere")
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("no stop matches", err)


class CompareTests(Fixture):
    def test_three_engines_agree(self):
        code, out, _ = run("compare", str(self.city), "A1", "C3")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("dijkstra", out)
        self.assertIn("raptor", out)

    def test_json_reports_agreement(self):
        code, out, _ = run("compare", str(self.city), "A1", "C3", "--json")
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["agree"])
        self.assertEqual(payload["mismatches"], [])
        self.assertEqual(len(payload["engines"]), 3)


class ProfileTests(Fixture):
    def test_finds_bands(self):
        code, out, _ = run("profile", str(self.city), "A1", "C3", "--from", "07:00", "--to", "08:00")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("bands", out)

    def test_svg_is_written(self):
        target = Path(self.folder.name) / "chart.svg"
        code, _, _ = run("profile", str(self.city), "A1", "C3", "--from", "07:00", "--to", "08:00", "--svg", str(target))
        self.assertEqual(code, EXIT_OK)
        root = ElementTree.fromstring(target.read_text(encoding="utf-8"))
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")

    def test_json_has_samples_and_bands(self):
        code, out, _ = run("profile", str(self.city), "A1", "C3", "--json", "--step", "300")
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertGreater(len(payload["samples"]), 1)
        self.assertGreater(len(payload["bands"]), 1)
        self.assertTrue(payload["monotone"])


class CheckTests(Fixture):
    def test_a_good_timetable(self):
        code, out, _ = run("check", str(self.city))
        self.assertEqual(code, EXIT_OK)
        self.assertIn("ok", out)

    def test_a_broken_timetable_is_exit_three(self):
        broken = Path(self.folder.name) / "broken.json"
        broken.write_text(json.dumps({"stops": ["A"], "routes": []}), encoding="utf-8")
        code, _, err = run("check", str(broken))
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("error", err)

    def test_a_journey_round_trips_through_json(self):
        _, out, _ = run("route", str(self.city), "A1", "C3", "--json")
        journey_path = Path(self.folder.name) / "journey.json"
        journey_path.write_text(json.dumps(json.loads(out)["journey"]), encoding="utf-8")
        code, out, _ = run("check", str(self.city), "--journey", str(journey_path))
        self.assertEqual(code, EXIT_OK)
        self.assertIn("every leg matches", out)

    def test_the_whole_payload_also_checks(self):
        _, out, _ = run("route", str(self.city), "A1", "C3", "--json")
        payload_path = Path(self.folder.name) / "payload.json"
        payload_path.write_text(out, encoding="utf-8")
        code, out, _ = run("check", str(self.city), "--journey", str(payload_path))
        self.assertEqual(code, EXIT_OK)
        self.assertIn("every leg matches", out)

    def test_a_tampered_journey_is_exit_two(self):
        _, out, _ = run("route", str(self.city), "A1", "C3", "--json")
        journey = json.loads(out)["journey"]
        journey["legs"][0]["arrival"] = "23:59"
        journey_path = Path(self.folder.name) / "tampered.json"
        journey_path.write_text(json.dumps(journey), encoding="utf-8")
        code, out, _ = run("check", str(self.city), "--journey", str(journey_path))
        self.assertEqual(code, EXIT_DISAGREE)
        self.assertIn("problem", out)

    def test_a_journey_file_that_is_not_json_is_exit_three(self):
        journey_path = Path(self.folder.name) / "bad.json"
        journey_path.write_text("{oops", encoding="utf-8")
        code, _, err = run("check", str(self.city), "--journey", str(journey_path))
        self.assertEqual(code, EXIT_BAD_INPUT)

    def test_a_journey_missing_a_field_is_exit_three(self):
        journey_path = Path(self.folder.name) / "partial.json"
        journey_path.write_text(json.dumps({"destination": "C3"}), encoding="utf-8")
        code, _, err = run("check", str(self.city), "--journey", str(journey_path))
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("origin", err)

    def test_a_journey_to_an_unknown_stop_is_exit_three(self):
        _, out, _ = run("route", str(self.city), "A1", "C3", "--json")
        journey = json.loads(out)["journey"]
        journey["destination"] = "Z9"
        journey_path = Path(self.folder.name) / "unknown.json"
        journey_path.write_text(json.dumps(journey), encoding="utf-8")
        code, _, err = run("check", str(self.city), "--journey", str(journey_path))
        self.assertEqual(code, EXIT_BAD_INPUT)
        self.assertIn("unknown stop", err)


class GenTests(unittest.TestCase):
    def test_writes_a_loadable_file(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "made.json"
            code, out, _ = run("gen", "--stops", "9", "--lines", "3", "--seed", "2", "--out", str(target))
            self.assertEqual(code, EXIT_OK)
            self.assertIn("wrote", out)
            code, _, _ = run("check", str(target))
            self.assertEqual(code, EXIT_OK)

    def test_prints_to_stdout(self):
        code, out, _ = run("gen", "--stops", "6", "--lines", "2", "--seed", "1")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("routes", json.loads(out))

    def test_one_trip_per_line(self):
        code, out, _ = run("gen", "--stops", "6", "--lines", "2", "--seed", "1", "--headway", "600")
        lines = [line for line in out.splitlines() if line.strip().startswith('["')]
        self.assertTrue(lines)
        self.assertTrue(all(line.count("[") == 1 for line in lines))


class DemoAndExamplesTests(unittest.TestCase):
    def test_demo_holds(self):
        code, out, _ = run("demo", "--only", "walk-chains")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("holds", out)

    def test_demo_knows_when_a_claim_is_missing(self):
        code, _, out_err = run("demo", "--only", "nonsense")
        self.assertEqual(code, EXIT_BAD_INPUT)

    def test_every_example_loads_and_agrees(self):
        from interchange.timetable import Timetable

        root = Path(__file__).resolve().parent.parent / "examples"
        files = sorted(root.glob("*.json"))
        self.assertTrue(files, "the repository ships examples")
        for path in files:
            code, _, err = run("check", str(path))
            self.assertEqual(code, EXIT_OK, f"{path.name}: {err}")
            timetable = Timetable.load(path)
            origin, destination = timetable.stop_order[0], timetable.stop_order[-1]
            code, out, err = run("compare", str(path), origin, destination, "--json")
            self.assertEqual(code, EXIT_OK, f"{path.name}: {err}")
            self.assertTrue(json.loads(out)["agree"], path.name)


if __name__ == "__main__":
    unittest.main()
