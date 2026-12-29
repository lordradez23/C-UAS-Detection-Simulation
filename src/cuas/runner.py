"""Runs a scenario through the simulator and the tracker, and records everything."""

import hashlib
import json
import platform
import subprocess
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from cuas import __version__
from cuas.contracts import (
    SCHEMA_VERSION,
    Plot,
    SensorSite,
    SensorStatus,
    Signature,
    SignatureReport,
    Track,
)
from cuas.detect.alerts import AlertManager, AlertSettings
from cuas.detect.authorisation import Assessor, ThreatSettings
from cuas.detect.classifier import Classifier, Evidence
from cuas.detect.cueing import DwellPlanner, choose_cues
from cuas.detect.fusion import FusionSettings, FusionTracker
from cuas.detect.tracker import NearestNeighbourTracker, TrackerSettings
from cuas.eventlog import EventLog
from cuas.scenario import Scenario
from cuas.sim.simulator import Simulator

EVENTS_FILE = "events.jsonl"
MANIFEST_FILE = "manifest.json"
SIGNATURES_FILE = "signatures.npy"
CUE_PERIOD_S = 0.5
DWELL_PERIOD_S = 1.0
DECISION_PERIOD_S = 1.0

Settings = FusionSettings | TrackerSettings  # the type chooses the tracker


class Tracker(Protocol):
    def receive(self, status: SensorStatus, plots: Sequence[Plot]) -> None: ...
    def advance(self, now: float) -> None: ...
    def tracks_at(self, time: float) -> list[Track]: ...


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


def _make_tracker(scenario: Scenario, sites: list[SensorSite], settings: Settings) -> Tracker:
    if isinstance(settings, FusionSettings):
        return FusionTracker(sites, settings, scenario.terrain)
    return NearestNeighbourTracker(sites, settings)


def _simulate(
    scenario: Scenario,
    sites: list[SensorSite],
    tracker: Tracker,
    classifier: Classifier,
    log: EventLog,
) -> list[Signature]:
    """Deliver reports as they arrive; sample truth and tracks at regular times.

    A sample at time t uses only reports that had arrived by t, so tracking error
    includes the effect of sensor delay. Returns every radar signature, in the order
    of the recorded reports about them.
    """
    simulator = Simulator(scenario)
    planner = DwellPlanner(sites, scenario.site.zones)
    assessor = Assessor(sites, scenario.site.zones, scenario.approved_flights)
    alerts = AlertManager()
    signatures: list[Signature] = []
    sample_every = round(scenario.report_period_s / scenario.step_s)
    cue_every = max(1, round(CUE_PERIOD_S / scenario.step_s))
    dwell_every = max(1, round(DWELL_PERIOD_S / scenario.step_s))
    decide_every = max(1, round(DECISION_PERIOD_S / scenario.step_s))
    lost: tuple[str, ...] = ()
    for step in range(simulator.steps + 1):
        for report in simulator.advance():
            log.append(report.status)
            for plot in report.plots:
                log.append(plot)
            for identity in report.identities:
                log.append(identity)
            tracker.receive(report.status, report.plots)
            classifier.hear(report.status, report.plots)
            assessor.receive(report.status, report.identities)
        now = simulator.time
        tracker.advance(now)
        for signature in simulator.signatures():
            opinion = classifier.observe(signature)
            planner.done(signature.track_id, signature.measured_at)
            signatures.append(signature)
            log.append(
                SignatureReport(
                    sensor_id=signature.sensor_id,
                    track_id=signature.track_id,
                    measured_at=signature.measured_at,
                    arrived_at=signature.arrived_at,
                    sha256=hashlib.sha256(signature.power_db.tobytes()).hexdigest(),
                    class_probabilities=opinion,
                )
            )
        sampling = step % sample_every == 0
        tracks: list[Track] = []
        if sampling or any(step % every == 0 for every in (cue_every, dwell_every, decide_every)):
            tracks = classifier.classify(tracker.tracks_at(now))
        if classifier.wants_signatures and step % dwell_every == 0:
            simulator.dwell(planner.requests(tracks))
        if step % cue_every == 0:
            for cue in choose_cues(sites, scenario.site.zones, tracks):
                simulator.cue(cue)
                log.append(cue)
        if step % decide_every == 0:
            assessments = assessor.assess(tracks)
            for assessment in assessments:
                log.append(assessment)
            for alert in alerts.update(assessments, now):
                log.append(alert)
            assessor.forget(alerts.known)
        if sampling:
            log.append({"type": "sample", "time": now})
            for truth in simulator.world.truth(now):
                log.append(truth)
            for track in tracks:
                log.append(track)
            if isinstance(tracker, FusionTracker):
                coverage = tracker.coverage_at(now)
                if coverage.lost != lost:
                    lost = coverage.lost
                    log.append(coverage)
    return signatures


def run(
    scenario: Scenario,
    directory: Path,
    settings: Settings | None = None,
    evidence: Evidence = Evidence.ALL,
    *,
    keep_signatures: bool = False,
) -> RunResult:
    """Run into ``directory``, which must not already hold a run.

    ``evidence`` is what the classifier may use. ``keep_signatures`` also saves every
    long radar dwell, whole decibels as int8, one per ``signature`` event.
    """
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in (EVENTS_FILE, MANIFEST_FILE)):
        raise FileExistsError(f"{directory} already contains a run")

    settings = settings or FusionSettings()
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
        "tracker": {"type": type(settings).__name__, **asdict(settings)},
        "classifier": {"evidence": evidence},
        "threat": asdict(ThreatSettings()),
        "alerts": asdict(AlertSettings()),
    }
    with EventLog(directory / EVENTS_FILE) as log:
        log.append(header)
        tracker = _make_tracker(scenario, sites, settings)
        signatures = _simulate(scenario, sites, tracker, Classifier(evidence, sites), log)
    if keep_signatures:
        power = np.array([s.power_db for s in signatures])
        np.save(directory / SIGNATURES_FILE, np.clip(np.round(power), -20, 100).astype(np.int8))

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
