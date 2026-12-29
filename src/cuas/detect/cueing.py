"""Decides where the camera looks (SRS-TRK-08)."""

import math
from collections.abc import Sequence

from cuas.contracts import Cue, ObjectClass, SensorKind, SensorSite, Track

BOUNDARY_M = 500.0  # radius of the critical zone at the reference site


def priority(track: Track, boundary_m: float = BOUNDARY_M) -> float:
    """Highest for tracks that are close to the boundary in time and not yet identified."""
    x, y, _, vx, vy, _ = track.state
    distance = math.hypot(x, y)
    closing = -(x * vx + y * vy) / max(distance, 1.0)
    # Something not approaching still counts as though drifting in at 1 m/s.
    time_left = max(distance - boundary_m, 0.0) / max(closing, 1.0)
    known = max(p for c, p in track.class_probabilities.items() if c is not ObjectClass.UNKNOWN)
    return (1.1 - known) / (10.0 + time_left)


def choose_cues(sites: Sequence[SensorSite], tracks: Sequence[Track]) -> list[Cue]:
    """Point every camera at the track with the highest priority."""
    if not tracks:
        return []
    best = max(tracks, key=lambda t: (priority(t), -t.track_id))
    return [
        Cue(sensor_id=site.sensor_id, track_id=best.track_id, time=best.time, state=best.state)
        for site in sites
        if site.sensor_kind is SensorKind.EO_IR
    ]
