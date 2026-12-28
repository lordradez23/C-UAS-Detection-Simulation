"""Runs a scenario and records it."""

import json
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cuas import __version__
from cuas.contracts import SCHEMA_VERSION
from cuas.eventlog import EventLog
from cuas.scenario import Scenario
from cuas.sim.schedule import sensor_reports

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


def run(scenario: Scenario, directory: Path) -> RunResult:
    """Run into ``directory``, which must not already hold a run."""
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in (EVENTS_FILE, MANIFEST_FILE)):
        raise FileExistsError(f"{directory} already contains a run")

    config = scenario.model_dump(mode="json")
    with EventLog(directory / EVENTS_FILE) as log:
        log.append({"type": "header", "schema_version": SCHEMA_VERSION, "scenario": config})
        for report in sensor_reports(scenario):
            log.append(report)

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
