"""A recorded run, read back into memory for scoring."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cuas.contracts import SCHEMA_VERSION, Alert, Track, TrackStatus
from cuas.eventlog import read_events
from cuas.sim.truth import TruthState


class ReportError(Exception):
    """The recording cannot be scored."""


@dataclass(frozen=True)
class Recording:
    header: dict[str, Any]
    times: list[float]  # at which tracks and truth were sampled
    truths: dict[float, list[TruthState]]
    tracks: dict[float, list[Track]]  # confirmed only
    alerts: list[Alert]  # every change, in order


def load_recording(events_file: Path) -> Recording:
    events = read_events(events_file)
    header = next(events, None)
    if header is None or header.get("type") != "header":
        raise ReportError(f"{events_file}: no header")
    if header["schema_version"] != SCHEMA_VERSION:
        raise ReportError(
            f"{events_file}: recorded in format {header['schema_version']}, "
            f"this version reads {SCHEMA_VERSION}"
        )
    truths: dict[float, list[TruthState]] = defaultdict(list)
    tracks: dict[float, list[Track]] = defaultdict(list)
    times: list[float] = []
    alerts: list[Alert] = []
    for event in events:
        match event["type"]:
            case "sample":
                times.append(event["time"])
            case "truth":
                truths[event["time"]].append(TruthState.model_validate(event))
            case "alert":
                alerts.append(Alert.model_validate(event))
            case "track":
                track = Track.model_validate(event)
                if track.status is TrackStatus.CONFIRMED:
                    tracks[track.time].append(track)
    return Recording(header, times, truths, tracks, alerts)
