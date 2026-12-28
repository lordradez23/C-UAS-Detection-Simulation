# C-UAS Detection Simulation

Final-year project: *Design and Simulation of an Unauthorized UAV/Drone Detection System for Restricted Airspace Environments.*

A physics-based, fully simulated multi-sensor system (radar, passive RF, acoustic, EO/IR) that detects, tracks and classifies small drones, decides whether each is authorised, and measures its own performance statistically. Detection only: no jamming, spoofing or interception.

**Status:** specification. No simulator code exists yet.

| Read in this order | What it answers |
|---|---|
| [Product requirements (PRD)](docs/01-PRD.md) | What is being built, for whom, what the research claim is |
| [Requirements specification (SRS)](docs/02-SRS.md) | Exactly what it must do, the architecture, the models, how each requirement is tested |
| [Build plan](docs/03-build-plan.md) | The order of work, exit criteria, what to cut, defence preparation |
| [Feasibility budget](docs/analysis/feasibility.py) | The arithmetic behind the performance targets: `python3 docs/analysis/feasibility.py` |
