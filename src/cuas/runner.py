"""Runs a scenario through the simulator and the tracker, and records everything."""

import json
import platform
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from cuas import __version__
from cuas.contracts import SCHEMA_VERSION, SensorHealth, SensorKind, SensorSite
from cuas.detect.cueing import choose_cues
from cuas.detect.tracker import NearestNeighbourTracker, TrackerSettings
from cuas.eventlog import EventLog
from cuas.scenario import Scenario
from cuas.sim.simulator import Simulator

EVENTS_FILE = "events.jsonl"
MANIFEST_FILE = "manifest.json"


@dataclass(frozen=True)
class RunResult:
    directory: Path
    events: int
    sha256: str


def _source_revision() -> str:
    """Git revision of this source tree, marked if it has uncommitted changes."""
    try:
        completed = subprocess.run(
            ["git", "describe", "--always", "--dirty", "--abbrev=40", "--exclude=*"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return completed.stdout.strip()


def _simulate(
    scenario: Scenario, sites: list[SensorSite], tracker: NearestNeighbourTracker, log: EventLog
) -> None:
    """Deliver reports as they arrive; sample truth and tracks at regular times.

    A sample at time t uses only reports that had arrived by t, so tracking error
    includes the effect of sensor delay. Only radar feeds the tracker until Phase 4;
    the other sensors' plots are recorded.
    """
    simulator = Simulator(scenario)
    sample_every = round(scenario.report_period_s / scenario.step_s)
    for step in range(simulator.steps + 1):
        for report in simulator.advance():
            log.append(report.status)
            for plot in report.plots:
                log.append(plot)
            status = report.status
            if status.sensor_kind is SensorKind.RADAR and status.health is not SensorHealth.FAILED:
                tracker.process(status.sensor_id, status.measured_at, report.plots)
                for cue in choose_cues(sites, tracker.tracks_at(simulator.time)):
                    simulator.cue(cue)
                    log.append(cue)
        if step % sample_every == 0:
            now = simulator.time
            log.append({"type": "sample", "time": now})
            for truth in simulator.world.truth(now):
                log.append(truth)
            for track in tracker.tracks_at(now):
                log.append(track)


def run(scenario: Scenario, directory: Path, settings: TrackerSettings | None = None) -> RunResult:
    """Run into ``directory``, which must not already hold a run."""
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in (EVENTS_FILE, MANIFEST_FILE)):
        raise FileExistsError(f"{directory} already contains a run")

    settings = settings or TrackerSettings()
    sites = [
        SensorSite(
            sensor_id=s.id,
            sensor_kind=s.kind,
            position=s.position,
            coverage_m=s.coverage_m,
            period_s=s.period_s,
        )
        for s in scenario.sensors
    ]
    header = {
        "type": "header",
        "schema_version": SCHEMA_VERSION,
        "scenario": scenario.model_dump(mode="json"),
        "tracker": asdict(settings),
    }
    with EventLog(directory / EVENTS_FILE) as log:
        log.append(header)
        _simulate(scenario, sites, NearestNeighbourTracker(sites, settings), log)

    # Environment details stay out of the hashed log so they cannot disguise or fake a change.
    manifest = {
        "scenario": scenario.name,
        "seed": scenario.seed,
        "events": log.count,
        "sha256": log.sha256,
        "cuas_version": __version__,
        "source_revision": _source_revision(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "machine": platform.machine(),
    }
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return RunResult(directory, log.count, log.sha256)
