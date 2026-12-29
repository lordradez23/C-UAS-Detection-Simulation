"""Pairs recorded tracks with what they were really following."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cuas.contracts import ObjectClass, Track
from cuas.evaluate.recording import load_recording

PAIRING_M = 50.0


@dataclass(frozen=True)
class IdentifiedTrack:
    """One track at one moment, with the true identity of the nearest object."""

    track: Track
    target_id: str
    object_class: ObjectClass
    confirmed_s: float  # since this track number was first confirmed


def identify(events_file: Path) -> list[IdentifiedTrack]:
    """Every sample of a confirmed track that is within 50 m of a real object, in time order."""
    recording = load_recording(events_file)
    truths = recording.truths
    first: dict[int, float] = {}
    found = []
    for track in (t for time in recording.times for t in recording.tracks[time]):
        started = first.setdefault(track.track_id, track.time)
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
                    track.time - started,
                )
            )
    return found
