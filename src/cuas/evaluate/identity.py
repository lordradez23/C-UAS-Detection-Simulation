"""Pairs recorded tracks with what they were really following."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cuas.contracts import ObjectClass, Track, TrackStatus
from cuas.eventlog import read_events
from cuas.sim.truth import TruthState

PAIRING_M = 50.0


@dataclass(frozen=True)
class IdentifiedTrack:
    """One track at one moment, with the true identity of the nearest object."""

    track: Track
    target_id: str
    object_class: ObjectClass
    confirmed_s: float | None  # since this track number was first confirmed


def identify(events_file: Path) -> list[IdentifiedTrack]:
    """Every recorded track sample that is within 50 m of a real object, in time order."""
    truths: dict[float, list[TruthState]] = defaultdict(list)
    tracks: list[Track] = []
    for event in read_events(events_file):
        if event["type"] == "truth":
            state = TruthState.model_validate(event)
            truths[state.time].append(state)
        elif event["type"] == "track":
            tracks.append(Track.model_validate(event))
    first: dict[int, float] = {}
    found = []
    for track in tracks:
        if track.status is TrackStatus.CONFIRMED:
            first.setdefault(track.track_id, track.time)
        started = first.get(track.track_id)
        present = truths.get(track.time)
        if not present:
            continue
        gaps = np.linalg.norm(
            np.array([t.state[:3] for t in present]) - np.array(track.state[:3]), axis=1
        )
        nearest = int(np.argmin(gaps))
        if gaps[nearest] <= PAIRING_M:
            real = present[nearest]
            found.append(
                IdentifiedTrack(
                    track,
                    real.target_id,
                    real.object_class,
                    None if started is None else track.time - started,
                )
            )
    return found
