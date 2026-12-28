"""Runs a scenario through the simulator and the tracker, and records everything."""

import json
import platform
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from cuas import __version__
from cuas.contracts import SCHEMA_VERSION, SensorKind, SensorSite
from cuas.detect.tracker import NearestNeighbourTracker, TrackerSettings
from cuas.eventlog import EventLog
from cuas.scenario import Scenario
from cuas.sim.motion import world_at
from cuas.sim.schedule import SensorReport, sensor_reports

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


def _simulate(scenario: Scenario, tracker: NearestNeighbourTracker, log: EventLog) -> None:
    """Deliver reports as they arrive; sample truth and tracks at regular times.

    A sample at time t uses only reports that had arrived by t, so tracking error
    includes the effect of sensor delay.
    """

    def deliver(report: SensorReport) -> None:
        log.append(report.status)
        for plot in report.plots:
            log.append(plot)
        if report.status.sensor_kind is SensorKind.RADAR:
            tracker.process(report.status.sensor_id, report.status.measured_at, report.plots)

    reports = sensor_reports(scenario)
    pending = next(reports, None)
    period_steps = round(scenario.report_period_s / scenario.step_s)
    for step in range(0, round(scenario.duration_s / scenario.step_s) + 1, period_steps):
        now = step * scenario.step_s
        while pending is not None and pending.status.arrived_at <= now:
            deliver(pending)
            pending = next(reports, None)
        log.append({"type": "sample", "time": now})
        for truth in world_at(scenario, now):
            log.append(truth)
        for track in tracker.tracks_at(now):
            log.append(track)
    while pending is not None:
        deliver(pending)
        pending = next(reports, None)


def run(scenario: Scenario, directory: Path, settings: TrackerSettings | None = None) -> RunResult:
    """Run into ``directory``, which must not already hold a run."""
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in (EVENTS_FILE, MANIFEST_FILE)):
        raise FileExistsError(f"{directory} already contains a run")

    settings = settings or TrackerSettings()
    sites = [
        SensorSite(sensor_id=s.id, sensor_kind=s.kind, position=s.position)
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
        _simulate(scenario, NearestNeighbourTracker(sites, settings), log)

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
