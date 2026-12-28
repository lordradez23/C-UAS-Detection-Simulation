# C-UAS Detection Simulation

Final-year project: *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments.*

A physics-based, fully simulated multi-sensor system (radar, passive RF, acoustic, EO/IR) that detects, tracks and classifies small drones, decides whether each is authorised, and measures its own performance statistically. Detection only: no jamming, spoofing or interception.

**Status:** Phase 0 (foundation) of the [build plan](docs/03-build-plan.md) is in place: scenario files, message formats, repeatable random streams, event recording and automated checks. Targets do not move and sensors do not detect anything yet; that starts in Phase 1.

## Run it

Needs [uv](https://docs.astral.sh/uv/), which installs the right Python and exact dependency versions.

```bash
uv sync --locked
```

```bash
uv run cuas run scenarios/s1-single-inbound.yaml
```

This records the run in `runs/s1-single-inbound-1/`: every message in `events.jsonl`, and the seed, code revision and content hash in `manifest.json`. The same scenario, seed and code always give the same hash.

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

## Documents

| Read in this order | What it answers |
|---|---|
| [Product requirements (PRD)](docs/01-PRD.md) | What is being built, for whom, what the research claim is |
| [Requirements specification (SRS)](docs/02-SRS.md) | Exactly what it must do, the architecture, the models, how each requirement is tested |
| [Build plan](docs/03-build-plan.md) | The order of work, exit criteria, what to cut, defence preparation |
| [Feasibility budget](docs/analysis/feasibility.py) | The arithmetic behind the performance targets: `python3 docs/analysis/feasibility.py` |
