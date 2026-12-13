# interchange

[![tests](https://github.com/18971181532/interchange/actions/workflows/tests.yml/badge.svg)](https://github.com/18971181532/interchange/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![license](https://img.shields.io/badge/license-MIT-blue)

**Three public-transit routers, one index, one answer — plus a checker that
re-derives a printed itinerary from the timetable alone.**

A journey planner is easy to write and hard to trust. Every implementation of
"the fastest way from A to B" hides a dozen small decisions: when a transfer is
charged, whether staying on the same vehicle counts as one ride, how a chain of
two footpaths is closed. None of those decisions shows up in the answer, so when
two planners disagree there is nothing to look at.

`interchange` makes them lookable. It implements three genuinely different
algorithms over the same validated index, requires them to report the same
arrival at **every** stop, and ships a separate checker that re-derives an
itinerary — every ride, every walk, every transfer — without running any of the
three.

![the pipeline: one timetable, three engines, one answer](docs/architecture.svg)

## What it does

Point it at a timetable JSON and it will:

- **plan** a journey, with legs, transfers and waiting, from any stop to any other;
- **compare** all three engines on the same query and report their arrival at
  every stop, plus how much work each one did to get there;
- **profile** a window of departure times and collapse the answer into bands —
  "leave up to nine minutes later and still arrive at the same minute";
- **check** a timetable on load, and re-check a printed itinerary against it;
- **generate** a reproducible timetable from a seed, so every number below can be
  rebuilt instead of trusted.

It does **not** read GTFS, draw a map, model fares, or know about real-time
delays. The model is deliberately small: stops, routes, trips, directed
footpaths, one transfer rule, one day.

## Install

Python 3.10 or newer. Nothing else: no third-party packages, no data files, no
network.

```bash
git clone https://github.com/18971181532/interchange
cd interchange
python -m interchange version        # interchange 1.0.0
python run_tests.py                  # 175 tests
python -m interchange demo           # 7 claims
```

Or install it as a command:

```bash
python -m pip install .
interchange route examples/grid12.json A1 C3 --at 08:00
```

## The model

A timetable is `stops`, `routes`, `trips` and `footpaths`.

```json
{
  "name": "grid-4x3-s3",
  "min_transfer": 60,
  "stops": [
    {"id": "A1", "name": "A1"},
    ...
  ],
  "footpaths": [
    {"source": "A1", "target": "A2", "seconds": 600}
  ],
  "routes": [
    {
      "id": "R1",
      "stops": ["A3", "B3", "C3", "D3"],
      "trips": [
        ["06:00", "06:03/06:03:20", "06:06:20/06:06:40", "06:09:40"],
        ...
      ]
    }
  ]
}
```

A time is `HH:MM` or `HH:MM:SS`; `arrival/departure` writes a dwell. Four
decisions do most of the work:

- **A ride is a whole boarding, not a hop.** `R1` from `A3` to `C3` passing
  through `B3` is *one* ride. Modelling it as two hops charges a transfer for
  staying on the same vehicle, and every answer comes out a transfer-time late.
  This is not hypothetical: it is the first bug in the notes below.
- **`min_transfer` is charged on every boarding except the first.** You are not
  transferring onto your first bus; you are standing at the stop.
- **Footpaths are directed, cost time, and chain.** A walk that follows a walk
  is two walks, not one.
- **No trip overtakes another within a route.** A later trip never arrives
  earlier at any stop of the same route. Where that is false the service is
  really a local and an express sharing a number, and should be two routes. The
  loader refuses such a route by name, because RAPTOR is only correct under it.

Everything is validated on load: unknown stops, backwards times, dwell at the
ends of a trip, footpaths that loop, duplicate ids, negative transfers.

## The three engines

All three read the same index and fill the same structure — one label per
`(stop, rides)` pair — so they differ only in *which* labels they reach.

| engine | how it searches | rides scanned, `grid20` A1→E4 |
| --- | --- | --- |
| `dijkstra` | time-dependent Dijkstra over `(stop, rides)` states; relaxes every ride you can still board | 50,188 |
| `csa` | sorts every ride by departure once, then scans the whole list, one pass per ride | 74,800 |
| `raptor` | one round per ride; each round scans only the routes that were reached in the previous one | 850 |

All three answer **08:33**. That is the point: 59× less work, byte-identical
arrival time, checked at all 20 stops.

```console
$ interchange compare examples/grid20.json A1 E4 --at 08:00

grid-5x4-s5
  20 stops · 6 routes · 510 trips · 3,740 rides · 62 footpaths · min transfer 1 min

A1 → E4 · query at 08:00 · 20 stops reached · no ride limit

  engine    arrival  labels  scanned  walks
  --------  -------  ------  -------  -----
  dijkstra    08:33     450   50,188  1,302
  csa         08:33     815   74,800  2,387
  raptor      08:33     963      850  2,233
  raptor scans 59× fewer connections than dijkstra; arrival times agree on 20 of 20 stops
```

`--transfers N` turns the ride limit into a round limit: RAPTOR stops after
`N + 1` rounds, and the other two obey the same cap.

## Journeys you can hand to someone

The printed itinerary is not the evidence. The evidence is the timetable:

```console
$ interchange route examples/island.json A D --at 07:00

one-way-footpath
  4 stops · 2 routes · 6 trips · 6 rides · 1 footpath · min transfer 2 min

A → D · query at 07:00 · engine raptor

A · leave 07:00 · arrive 07:24 (24 min elapsed)
  #  leg              from → to  depart  arrive  takes
  -  ---------------  ---------  ------  ------  -----
  1  ride R1          A → B       07:00   07:08  8 min
  2  walk             B → C       07:08   07:11  3 min
     wait 4 min at C
  3  ride R2          C → D       07:15   07:24  9 min
  2 rides, 1 change, 3 min on foot

  raptor: 4 labels, 2 connections scanned, 1 footpath step, 3 rounds
```

`route --json` writes this journey — and the work each engine did to find it —
as JSON. `check --journey` reads it back, bare or as part of that payload, and
re-derives every leg from the timetable alone: wrong time, wrong route, a ride
that boards one second after alighting, a footpath that does not exist — each
one is named. Tamper with the file and it exits `2`.

```console
$ interchange route examples/island.json D A
  no journey: A cannot be reached from D          # exit 1, one-way footpath
```

## Departure profiles

Leaving later never gets you there earlier — that is a theorem, not an
observation, since a later departure can only catch a subset of the services an
earlier one could. What *is* surprising is how wide the steps are.

```console
$ interchange profile examples/grid20.json A1 D4 --from 07:30 --to 08:10 --step 60

grid-5x4-s5
  20 stops · 6 routes · 510 trips · 3,740 rides · 62 footpaths · min transfer 1 min

A1 → D4 · every 1 min from 07:30 to 08:10 · engine raptor

  █▁▁▂▃▄▄▅▆▇█▁▁▂▃▄▄▅▆▇█▁▁▂▃▄▄▅▆▇█▁▁▂▃▄▄▅▆▇█   (wait 29 min 40 s … 38 min 40 s)

  leaving      arriving  window
  -----------  --------  -------------
  07:30–07:30  07:59:40  one departure
  07:31–07:40  08:09:40          9 min
  07:41–07:50  08:19:40          9 min
  07:51–08:00  08:29:40          9 min
  08:01–08:10  08:39:40          9 min

  41 departures · 5 bands · the widest band lets you leave 9 min later and still arrive at 08:09:40
```

Nine minutes of slack, and the report says so instead of printing one number.
`--svg chart.svg` writes the staircase.

![arrival against departure](docs/profile.svg)

## Exit codes

| code | meaning |
| --- | --- |
| `0` | a journey was found; for `compare`, all three engines agree everywhere |
| `1` | no journey exists from that origin to that destination |
| `2` | the tool caught itself: engines disagree, or an itinerary fails its checker |
| `3` | bad input: missing file, malformed JSON, unknown stop, invalid timetable |

The third line is the interesting one. A router that cannot notice its own three
implementations contradicting each other is not evidence of anything.

## The examples

| file | stops | routes | trips | rides | footpaths | what it shows |
| --- | --- | --- | --- | --- | --- | --- |
| `examples/island.json` | 4 | 2 | 6 | 6 | 1 | a one-way footpath; `D → A` has no answer |
| `examples/grid12.json` | 12 | 4 | 340 | 1,785 | 34 | a small grid where every query is fast |
| `examples/grid20.json` | 20 | 6 | 510 | 3,740 | 62 | enough work for the comparison to mean something |

Both grids are generated, not hand-typed:

```console
$ interchange gen --stops 20 --lines 6 --seed 5 --headway 600 --out examples/grid20.json
$ interchange gen --stops 4  --lines 2 --seed 1                     # JSON to stdout
```

## Project layout

```
interchange/
  timetable.py    the model: parse, validate, index rides, footpaths, trip departures
  timeutil.py     HH:MM[S] in, human durations out
  journey.py      legs, journeys, and the validator that re-derives them
  engines/
    base.py       the shared label bookkeeping and the walk closure
    dijkstra.py   the slow, obvious engine
    csa.py        connection scan
    raptor.py     round-based route scanning
  profile.py      departure windows, bands, monotonicity
  report.py       what each verb prints, and the data behind it
  render.py       tables, itineraries, sparklines, SVG
  ink.py          colour, when the output is a terminal
  synth.py        the deterministic grid-city generator
  demo.py         seven claims, each an assertion about this code
  cli.py          seven verbs, four exit codes
examples/         island.json, grid12.json, grid20.json
docs/             architecture.svg, profile.svg
tests/            175 tests over eight modules plus a second random generator
```

## Tests

`python run_tests.py` runs 175 tests in about two seconds. The ones worth
knowing about:

- **Agreement is exhaustive, not sampled.** `tests/support.py` builds random
  timetables — random stops, route shapes, trips, footpaths, transfer rules —
  with no code shared with the grid generator. Twelve seeds, every ordered pair
  of stops, two departure times each, all three engines: the arrival at every
  stop must be identical. A second test repeats it with ride limits.
- **Every journey is cross-examined.** Each engine's itinerary for each pair is
  re-validated against the timetable. `tests/test_journey.py` then forges
  thirteen kinds of lie — wrong departure time, wrong route, disconnected leg,
  boarding below the minimum transfer, a walk nobody can make — and requires the
  checker to catch each one.
- **The invariants hold on their own.** Arrival never improves with fewer rides;
  a profile is monotone and its bands partition its samples; Dijkstra's labels
  stay inside `stops × (rides + 1)`; RAPTOR never scans more than a whole
  timetable per round.
- **The CLI is tested as a CLI.** 30 tests for exit codes, `--json` payloads,
  the `route --json → check --journey` round trip, SVG parsed as XML, and a
  report that survives a console whose code page has no arrow in it.

CI runs the suite on Ubuntu, macOS and Windows across Python 3.10–3.13, then
re-checks each exit code as a shell assertion, parses the generated SVG, and
installs the package with `pip install .`.

`interchange demo` re-asserts the headline claims against the shipped code:

```
agree              162 queries × 9 stops = 1,458 arrival times compared, 0 disagreements
fewer-scans        dijkstra 50,188   csa 74,800   raptor 850   —  same arrival, 59×
rounds             a transfer limit is a round limit
itineraries-check  36 itineraries, re-checked against the timetable alone
walk-chains        two footpaths in a row cost two walks, not one
overtaking         the loader rejects a route whose trips overtake
staircase          121 departures collapse into 9 bands
```

## Notes from building it

Every one of these was found by an oracle — the three-way comparison, the
itinerary validator, or brute force on random timetables — not by reading code.

1. **A transfer charged per hop.** The first version turned every adjacent pair
   of stops into a "connection". Riding through an intermediate stop then looked
   like a transfer, and `grid12` answered `08:18` where the truth was `08:16:20`.
   Fixed by making a connection a whole ride: `n(n-1)/2` of them per trip.
2. **A single footpath pass.** Walks were relaxed once per round, so a walk after
   a walk lost the second hop and arrived exactly one walk late. `min_transfer`
   is not the only thing that chains.
3. **RAPTOR's "one boarding per route".** Taking the stop reached earliest and
   boarding there is wrong twice: the earliest stop may have no catchable trip
   left (seed 5), and a stop reached slightly later but further along the line
   can be strictly better (seed 10). Both showed up as a handful of
   disagreements among thousands of comparisons, and each needed a different
   fix.
4. **An uncapped Dijkstra.** "The same arrival after one more ride" is always a
   new state, so the queue never emptied: 65 rounds for a 12-stop city. Every
   journey needs at most `stops` rides.
5. **A journey that failed its own checker.** RAPTOR wrote each hop's parent as
   the intermediate stop, so the itinerary claimed to have been at a place it
   had only passed through. The checker caught it in the same run that produced
   the answer.
6. **`min_transfer: "02:30"`.** Two and a half hours to one reader, two minutes
   thirty to another. Seconds only, and the loader says so.

## Licence

MIT.
