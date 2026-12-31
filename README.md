# C-UAS Detection Simulation

Final-year project: *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments.*

A complete software simulation of a protected site. Drones and birds fly past four simulated sensors: radar, a radio receiver, microphones and a camera. The system combines their reports, follows every object, tells drones from birds, checks whether each drone has permission, and raises alerts that state their reasons. An operator sees it live on a 3D map, and every result is measured against the known truth.

It only detects. There is no jamming, spoofing or interception.

![Console showing a drone with a false identity, its alert and the reasons for it](docs/results/phase-8/alert.png)

*The operator console. The drone at the bottom claims to be an approved survey but is not where it says, so it raises an alert. The approved survey, in green, is left alone.*

**Status:** complete. All planned phases are built, measured and documented. Two performance targets are missed, and are reported as such.

## The problem

A drone at 20 m/s covers the last 2.5 km to a protected site in 125 seconds. In that time a system must find it, be sure that it is not a bird, check whether it is allowed to be there, and tell a person.

No single sensor can do this:

| Sensor | Good at | Blind spot |
|---|---|---|
| Radar | Distance and speed, day and night | Hovering drones; birds look like drones |
| Radio receiver | Hears a drone's control link; birds never transmit | Drones that fly without transmitting |
| Microphones | Need no light and no transmission | Reach only about 200 m; wind and noise |
| Camera and infrared | Accurate direction; can follow a hovering drone | Fog, rain and night; must be told where to look |

## The research question

> How much does multi-sensor fusion improve detection of unauthorised drones over the best single sensor, and does it still hold when drones are radio-silent, hovering, or hidden among birds?

| Hypothesis | Answer |
|---|---|
| **H1** Combining four sensors tracks better than radar alone | **Supported** |
| **H2** Estimating whether a drone is transmitting keeps silent drones tracked | **Supported**, but simply ignoring silence does as well |
| **H3** Rotor signatures in the radar echo cut false alerts from birds | **Not supported** |

**The central idea.** Usual tracking logic lowers its confidence whenever a sensor misses a target. For a radio receiver that is wrong: silence may mean "no drone", or "a drone that is not transmitting". Here each track carries two probabilities, that the object exists and that it is transmitting, so a silent drone is recognised as silent instead of being dropped.

The mathematics is not new. The contribution is applying it to drones and measuring it against simpler choices; [Literature sources](docs/08-literature-sources.md) names the closest earlier work.

## How it works

```mermaid
flowchart LR
  W[Simulated world:<br/>drones, birds, hills, weather] --> S[Four sensors and an<br/>identity receiver]
  S --> T[Tracker: where is it,<br/>is it real, is it transmitting?]
  T --> C[Classifier: drone,<br/>bird or aircraft?]
  C --> A[Permission check<br/>and threat score]
  A --> O[Alerts and<br/>operator console]
  W -. truth .-> E[Scoring]
  T & A --> E
```

1. **World.** Moves every object and alone knows the truth.
2. **Sensors.** Report what real ones might: noisy, late, sometimes missing, sometimes false. Each follows a published type of equation, with assumed values for a generic device.
3. **Tracker.** Weighs all plausible pairings of reports and tracks (JPDA), and runs three motion models together (steady, manoeuvre, hover).
4. **Classifier.** Combines how the object moves, the pattern its rotors or wings leave in the radar echo, and whether a radio signal comes from its direction.
5. **Permission check.** Compares each drone with the approved flights. An identity counts only if it matches where the drone really is.
6. **Alerts.** Give a threat level and the reasons for it.
7. **Scoring.** Compares the recording with the truth afterwards.

**Steps 3 to 6 can never read the truth.** An automated test and an import check enforce this. Without it, no result here would mean anything.

## How it was built, from start to finish

Targets were written down first and never changed. Each phase had to pass a test before the next one relied on it.

| Phase | What was built | What came out |
|---|---|---|
| Planning | [Product requirements](docs/01-PRD.md), [specification](docs/02-SRS.md), [build plan](docs/03-build-plan.md) and a [feasibility budget](docs/analysis/feasibility.py) | A 3 km detection range is possible; birds, not receiver noise, are the main difficulty |
| 0. Foundation | Message formats, scenario files, repeatable random numbers, automatic checks | The same seed always gives the same recording |
| 1. Thin slice | One drone, one ideal radar, one tracker, one score | A working system from end to end |
| [2. Radar](docs/results/phase-2/README.md) | Realistic radar with noise, clutter and a blind spot for slow objects; a second, signal-level radar model | Both models agree with theory to within 0.014 |
| [3. Other sensors](docs/results/phase-3/README.md) | Radio receiver, microphones, camera, hills, buildings, weather, birds | All 21 checked points agree with their equations to within 0.007 |
| [4. Fusion](docs/results/phase-4/README.md) | The tracker that combines all four sensors | A hovering drone stays tracked 100% of the time, against 57% with the earlier radar-only tracker |
| [5. Classification](docs/results/phase-5/README.md) | Telling drones from birds, and a test on real radar echoes | Rotor signatures add 8.4 points of accuracy; the 90% target is missed |
| [6. Permission and alerts](docs/results/phase-6/README.md) | Approved flights, false identities, threat score, alerts | 0.15 false alerts per hour among 44 birds |
| [7. Experiments](docs/results/phase-7/README.md) | Tests of the three hypotheses, of failures and of wrong assumptions | Two hypotheses supported, one not. A tracker fault was found and repaired, and the experiments repeated on new seeds |
| [8. Console](docs/results/phase-8/README.md) | Live 3D map with alerts, sensor switches, weather and playback | 20 drones followed in real time; under 0.4 s from detection to screen |
| 9. Freeze | Repeat from a clean copy, audit of every requirement, [demonstration](docs/04-demonstration.md) and [defence](docs/06-defence-questions.md) preparation | [Every requirement checked](docs/05-verification.md): 53 "Must" requirements built, two of them short of their target |

## Results

| Result so far | Value |
|---|---|
| 0.01 m² drone at 20 m/s, confirmed by 3.0 km | 99.7% of 385 runs |
| Same at 40 m/s, confirmed by 2.7 km | 99.5% of 385 runs |
| False tracks in empty sky | None in 20 hours (95% interval up to 0.18 per hour) |
| Horizontal error at 1–2 km | 3.2 m at 20 m/s, 3.8 m at 40 m/s |
| All four sensors against radar alone, average over 8 scenarios (H1) | Error 102.5 m against 110.8 m; **supported** |
| Silent drones, share of time tracked: treating silence as absence, or estimating it (H2) | 66% against 95%; **supported**, but ignoring silence does as well |
| Rotor signatures added to motion, false alerts from birds (H3) | **Not supported**: motion alone already gave none in 10 hours |
| Drone or bird, balanced accuracy after 10 s | 84.4% over all ranges, **short of the 90% target**; 91% or more up to 2 km |
| False alerts, 44 birds and no drone | 0.15 per hour (95% interval 0.03 to 0.44); the limit is 1 |
| Alert within 10 s of confirmation | 99.5% of transmitting drones; **8.3% of silent ones, short of the 90% target**, though all are alerted on later |
| Trained on simulated echoes, tested on real ones from another radar | 77% to 90%, depending on the noise level assumed |

The first four rows use all four sensors in clear air, without birds or obstructions, and with assumed sensor parameters. The [Phase 2 results](docs/results/phase-2/README.md) check the radar model itself.

No single sensor sees a drone in every situation, which is the case for combining them:

![When each sensor detects the drone in four scenarios](docs/results/phase-3/who-sees-the-drone.png)

[Full Phase 3 results](docs/results/phase-3/README.md). Combining them helps most when a drone stops and hovers, where the radar alone loses it:

![Tracking error with different sensors in four scenarios](docs/results/phase-4/fusion-comparison.png)

[Full Phase 4 results](docs/results/phase-4/README.md), including where combining sensors does not help. Long radar looks that show rotors tell drones from birds better than motion alone, up to the range where the blades fade into noise:

![Accuracy against range for motion, radar signature and both](docs/results/phase-5/accuracy-vs-range.png)

[Full Phase 5 results](docs/results/phase-5/README.md), including the missed target.

[Full Phase 6 results](docs/results/phase-6/README.md): how alerts trade false alarms against delay, and which false identities are caught.

**[Full Phase 7 results](docs/results/phase-7/README.md)**: the three hypotheses, what each sensor adds, and where the system fails. Losing the radar, and vegetation moving faster than assumed, do the most harm:

![Extra error for each wrong assumption in two scenarios](docs/results/phase-7/wrong-assumptions.png)

The operator console, here showing a drone that borrows an approved identity ([Phase 8 results](docs/results/phase-8/README.md)):

![Console showing a drone with a false identity, its alert and the reasons for it](docs/results/phase-8/alert.png)

## Run it

Needs [uv](https://docs.astral.sh/uv/), which installs the right Python and exact dependency versions.

```bash
uv sync --locked
```

```bash
uv run cuas run scenarios/s1-single-inbound.yaml
```

This records the run in `runs/s1-single-inbound-1/`: every message in `events.jsonl`, the seed, code revision and content hash in `manifest.json`, and the scores in `report.json`. The same scenario, seed and code always give the same hash.

Score a recording again without rerunning it:

```bash
uv run cuas report runs/s1-single-inbound-1
```

Compare with the simple radar-only tracker, or change what the tracker concludes when it hears no radio signal (`emission`, `absence` or `ignored`):

```bash
uv run cuas run scenarios/s4-stop-and-hover.yaml --tracker radar-only
```

```bash
uv run cuas run scenarios/s3-radio-silent.yaml --rf-silence absence
```

Limit what the classifier may use (`motion`, `signature`, `both` or `none`; by default it also uses radio), here with birds only:

```bash
uv run cuas run scenarios/s5-birds-only.yaml --evidence motion
```

Open the live operator console, then visit <http://127.0.0.1:8000>. It needs no internet access. You can switch sensors off, change the weather, or play back any recording while it runs:

```bash
uv run cuas console
```

Run a small reference experiment, which compares all sensors with radar alone. The results should equal those in `docs/results/reference/`:

```bash
uv run cuas experiment experiments/reference.yaml --out runs/reference
```

Run the tests:

```bash
uv run pytest --cov
```

Trained classifiers are included. Training them again needs PyTorch, a large download, and is optional:

```bash
uv run --group train python experiments/classifier_training.py
```

The tests also write `build/traceability.md`, which lists the tests covering each SRS requirement.

## Scenarios

| File | What it tests |
|---|---|
| `s1-single-inbound` | One drone flying straight in |
| `s2-fast-low` | A fast drone hidden by a ridge and buildings |
| `s3-radio-silent` | A drone that stops transmitting |
| `s4-stop-and-hover` | A drone that stops, so the radar loses it |
| `s5-birds-only` | 44 birds and no drone |
| `s6-through-a-flock` | A drone flying through a flock |
| `s7-five-drones` | Five drones arriving together |
| `s8-authorised-and-false` | An approved flight that strays, and a drone with a false identity |

All share the site in `scenarios/common/`. Weather, terrain and sensor faults can be added to any of them.

## Layout

| Path | Contents |
|---|---|
| `src/cuas/contracts.py` | Messages passed between modules |
| `src/cuas/sim/` | Simulated world and sensors; may read ground truth |
| `src/cuas/detect/` | Tracking, classification, authorisation; blocked from ground truth |
| `src/cuas/detect/trained/` | Trained classifiers, stored as plain arrays |
| `src/cuas/evaluate/` | Scoring against ground truth |
| `src/cuas/console/` | Server for the operator console, and the finished web page |
| `console/` | Source of that web page |
| `scenarios/` | Scenario files |
| `experiments/` | Scripts and experiment files that produce the tables and figures in `docs/results/` |

## Documents

| Read in this order | What it answers |
|---|---|
| [Product requirements (PRD)](docs/01-PRD.md) | What is being built, for whom, what the research claim is |
| [Requirements specification (SRS)](docs/02-SRS.md) | Exactly what it must do, the architecture, the models, how each requirement is tested |
| [Build plan](docs/03-build-plan.md) | The order of work, exit criteria, what to cut, defence preparation |
| [Demonstration guide](docs/04-demonstration.md) | What to show in ten minutes, step by step |
| [Verification](docs/05-verification.md) | Every requirement: met or missed, and the evidence |
| [Defence questions](docs/06-defence-questions.md) | Likely questions, with short answers |
| [Thesis outline](docs/07-thesis-outline.md) | Each chapter, and the evidence for it |
| [Literature sources](docs/08-literature-sources.md) | What to read for chapter 2, and how far each source was checked |
| [Feasibility budget](docs/analysis/feasibility.py) | The arithmetic behind the performance targets: `python3 docs/analysis/feasibility.py` |
