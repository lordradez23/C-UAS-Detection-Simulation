# C-UAS Detection Simulation

Final-year project: *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments.*

A physics-based, fully simulated multi-sensor system (radar, passive RF, acoustic, EO/IR) that detects, tracks and classifies small drones, decides whether each is authorised, and measures its own performance statistically. Detection only: no jamming, spoofing or interception.

**Status:** Phases 0 to 2 of the [build plan](docs/03-build-plan.md) are complete. Drones fly their routes past a realistic simulated radar that misses targets, raises false alarms and loses hovering drones. A multi-target tracker follows what it reports, and each recording is scored against the truth.

| Result so far | Value |
|---|---|
| 0.01 m² drone at 20 m/s, confirmed by 3.0 km | 99.7% of 385 runs |
| Same at 40 m/s, confirmed by 2.7 km | 99.2% of 385 runs |
| False tracks in empty sky | 0.90 per hour (95% interval 0.53 to 1.42) |

These use the radar alone, in clear air, without birds or obstructions, and with assumed radar parameters. [Full Phase 2 results](docs/results/phase-2/README.md). The RF, acoustic and camera sensors only report that they are running.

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

```bash
uv run pytest --cov
```

The tests also write `build/traceability.md`, which lists the tests covering each SRS requirement.

## Layout

| Path | Contents |
|---|---|
| `src/cuas/contracts.py` | Messages passed between modules |
| `src/cuas/sim/` | Simulated world and sensors; may read ground truth |
| `src/cuas/detect/` | Tracking, classification, authorisation; blocked from ground truth |
| `src/cuas/evaluate/` | Scoring against ground truth |
| `scenarios/` | Scenario files |
| `experiments/` | Scripts that produce the tables and figures in `docs/results/` |

## Documents

| Read in this order | What it answers |
|---|---|
| [Product requirements (PRD)](docs/01-PRD.md) | What is being built, for whom, what the research claim is |
| [Requirements specification (SRS)](docs/02-SRS.md) | Exactly what it must do, the architecture, the models, how each requirement is tested |
| [Build plan](docs/03-build-plan.md) | The order of work, exit criteria, what to cut, defence preparation |
| [Feasibility budget](docs/analysis/feasibility.py) | The arithmetic behind the performance targets: `python3 docs/analysis/feasibility.py` |
