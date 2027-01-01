# C-UAS Detection Simulation

Final-year project: *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments.*

A complete software simulation of a protected site. Drones and birds fly past four simulated sensors: radar, a radio receiver, microphones and a camera. The system combines their reports, follows every object, tells drones from birds, checks whether each drone has permission, and raises alerts that state their reasons. An operator sees it live on a 3D map, and every result is measured against the known truth.

It only detects. There is no jamming, spoofing or interception.

![Console showing a drone with a false identity, its alert and the reasons for it](docs/results/phase-8/alert.png)

*The operator console. The drone at the bottom claims to be an approved survey but is not where it says, so it raises an alert. The approved survey, in green, is left alone.*

**Status:** complete. All planned phases are built, measured and documented. Two performance targets are missed, and are reported as such.

**Contents:** [Two ways to use it](#two-ways-to-use-it) · [Problem](#the-problem) · [Question](#the-research-question) · [How it works](#how-it-works) · [Scenarios](#the-eight-scenarios) · [How it was built](#how-it-was-built-from-start-to-finish) · [Results](#results) · [Limits](#limits) · [Run it](#run-it-yourself) · [Layout](#layout) · [Documents](#documents)

## Two ways to use it

| On the web | On a computer |
|---|---|
| **<https://lordradez23.github.io/C-UAS-Detection-Simulation/>** | `uv run cuas console` |
| Nothing to install; tested in Chromium browsers such as Chrome and Edge | Works without internet |
| Recordings of all eight scenarios, or the real simulator running live inside the browser | The full program, with experiments and scoring |

Both use the same simulator and the same map. The address works once publishing has been switched on, as the [website plan](docs/09-website-plan.md) explains.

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
2. **Sensors.** Report what real ones might: noisy, late, sometimes missing, sometimes false. Each follows textbook equations, with assumed values for a generic device.
3. **Tracker.** Weighs all plausible pairings of reports and tracks (JPDA), and runs three motion models together (steady, manoeuvre, hover).
4. **Classifier.** Combines how the object moves, the pattern its rotors or wings leave in the radar echo, and whether a radio signal comes from its direction.
5. **Permission check.** Compares each drone with the approved flights. An identity counts only if it matches where the drone really is.
6. **Alerts.** Give a threat level and the reasons for it.
7. **Scoring.** Compares the recording with the truth afterwards.

**Steps 3 to 6 can never read the truth.** An automated test and an import check enforce this. Without it, no result here would mean anything.

## The eight scenarios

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

## How it was built, from start to finish

Targets were written down before anything was measured, and never changed. Each phase ended at a gate: something it had to show before the work moved on.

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

Ranges in brackets are 95% intervals. They cover chance within the simulation, not the difference between the simulation and a real site.

### Performance targets

| Target | Result | Met? |
|---|---|---|
| Drone at 20 m/s confirmed by 3.0 km in 90% of runs | 99.7% of 385 runs | Yes |
| Drone at 40 m/s confirmed by 2.7 km in 90% of runs | 99.5% of 385 runs | Yes |
| Horizontal error at 1–2 km no more than 15 m | 3.2 m at 20 m/s, 3.8 m at 40 m/s | Yes |
| At most 1 false alert per hour, with 44 birds and no drone | 0.15 per hour (0.03 to 0.44) | Yes |
| Alert within 10 s of confirmation in 90% of runs, drone transmitting | 99.5% (98.1 to 99.9) | Yes |
| The same, drone that never transmits | 8.3% (5.9 to 11.5); all are alerted on later, usually after 24 s | **No** |
| Drone or bird, 90% balanced accuracy after 10 s | 84.4% (81.6 to 87.4); above 90% up to 2 km | **No** |

Range and position error were measured in clear air, without birds or obstructions, for a 0.01 m² drone.

Both misses have the same cause. Beyond about 2 km the echo from the rotors sinks into the noise, and a silent drone and a bird are both a small moving dot.

### H1: combining sensors helps, mostly in two cases

Averaged over eight scenarios the tracking error fell from 110.8 m to 102.5 m, a gain of 8.3 m (7.7 to 8.8). It was largest when a drone hovers (31.5 m) and when five arrive together (16.8 m). Elsewhere it was 2 to 5 m.

![Extra error in each scenario when sensors are removed](docs/results/phase-7/fusion.png)

### H2: silence is not absence

| Five drones, of which | Silence means absent (usual) | Estimated (this project) | Silence ignored |
|---|---|---|---|
| none is silent | 98.9% | 99.0% | 99.3% |
| two are silent | 93.1% | 98.6% | 98.8% |
| all are silent | **66.0%** | **94.7%** | 94.5% |

*Share of time tracked.* The usual treatment is clearly wrong for silent drones. Ignoring silence tracks them as well as estimating it does. What the estimate adds is an answer to "is this drone transmitting?", which the operator sees.

### H3: rotor signatures did not cut false alerts

Movement alone already gave none in 10 simulated hours, so there was nothing left to improve. The signatures do help to classify a track early.

![Accuracy against range for motion, radar signature and both](docs/results/phase-5/accuracy-vs-range.png)

### Real radar echoes

A separate model, trained only on simulated echoes, scored 77% to 90% on public recordings from a real 77 GHz radar, depending on the noise level assumed.

## Limits

- **The numbers do not predict a real site.** Sensor values are assumed and the birds are simulated. Comparisons between configurations are the credible result.
- **Losing the radar is the worst failure.** Only the radar measures distance, so without it no new track can start.
- **Vegetation moving twice as fast as assumed** causes about 8 false alerts an hour with one drone, against a limit of 1.
- **A drone hovering in fog or heavy rain** is tracked only 55% of the time.
- **A copied identity is accepted** if the drone also sends its true position from inside the approved area. Only signed messages could prevent that.
- **Not built:** realistic flights from the PX4 autopilot, and export in the SAPIENT format. Both were optional.

Next steps would be a clutter map learnt while running, better rotor models, a second radar, signed identities, and field recordings.

## Run it yourself

You need Git and [uv](https://docs.astral.sh/uv/), which installs the right Python and exact dependency versions. It runs on Linux and Windows.

```bash
git clone https://github.com/lordradez23/C-UAS-Detection-Simulation.git
```

```bash
cd C-UAS-Detection-Simulation
```

```bash
uv sync --locked
```

### See it live

```bash
uv run cuas console
```

Then open <http://127.0.0.1:8000>, choose a scenario and press Start. You can switch sensors off, change the weather, change how radio silence is treated, or play back a recording. It needs no internet access. The [demonstration guide](docs/04-demonstration.md) gives a ten-minute sequence.

### Run and score one scenario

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

### Repeat an experiment

Run a small reference experiment, which compares all sensors with radar alone. The results should equal those in `docs/results/reference/`:

```bash
uv run cuas experiment experiments/reference.yaml --out runs/reference
```

Each results page names the script that made its tables and figures.

### Run the tests

```bash
uv run pytest --cov
```

There are 414 tests, covering 98% of the code. They, a strict type check and a style check run on every push. The sensor models are also compared with theory, and the tracker with the independent program [Stone Soup](https://github.com/dstl/Stone-Soup).

Trained classifiers are included. Training them again needs PyTorch, a large download, and is optional:

```bash
uv run --group train python experiments/classifier_training.py
```

The tests also write `build/traceability.md`, which lists the tests covering each SRS requirement.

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
| `website/` | The public website, which reuses the simulator and the console's map |
| `scenarios/` | Scenario files |
| `tests/` | Automated tests, named after the requirements they check |
| `docs/` | Requirements, plans, results and defence material |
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
| [Website plan](docs/09-website-plan.md) | How the same project runs on the web, in eight stages |
| [Feasibility budget](docs/analysis/feasibility.py) | The arithmetic behind the performance targets: `python3 docs/analysis/feasibility.py` |

## Built with

Python 3.12, NumPy and SciPy for the simulation, sensors and tracker, which were written for this project. scikit-learn and PyTorch train the classifiers. FastAPI serves the console, whose map uses TypeScript and three.js. On the website, Python runs through Pyodide. The [specification](docs/02-SRS.md), section 3.4, says what was built and what was reused, and why.

The real radar echoes are [public measurements](https://zenodo.org/records/5511912) by Karlsson, Jansson and Hämäläinen (CC BY 4.0). They are not included here.
