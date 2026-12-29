"""Runs a scenario from beginning to end and records everything."""

import json
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cuas import __version__
from cuas.detect.classifier import Evidence
from cuas.eventlog import EventLog
from cuas.pipeline import Pipeline, Settings
from cuas.scenario import Scenario

EVENTS_FILE = "events.jsonl"
MANIFEST_FILE = "manifest.json"
SIGNATURES_FILE = "signatures.npy"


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

    with EventLog(directory / EVENTS_FILE) as log:
        pipeline = Pipeline(scenario, log.append, settings, evidence)
        while not pipeline.finished:
            pipeline.step()
    if keep_signatures:
        power = np.array([s.power_db for s in pipeline.signatures])
        np.save(directory / SIGNATURES_FILE, np.clip(np.round(power), -20, 100).astype(np.int8))

    write_manifest(directory, scenario, log)
    return RunResult(directory, log.count, log.sha256)


def write_manifest(
    directory: Path, scenario: Scenario, log: EventLog, *, complete: bool = True
) -> None:
    """Say what was run, with what, and the hash of the result."""
    # Environment details stay out of the hashed log so they cannot disguise or fake a change.
    manifest = {
        "scenario": scenario.name,
        "seed": scenario.seed,
        "complete": complete,
        "events": log.count,
        "sha256": log.sha256,
        "cuas_version": __version__,
        "source_revision": _source_revision(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "machine": platform.machine(),
    }
    (directory / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
