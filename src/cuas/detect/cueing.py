"""Decides what the camera and the radar's long dwells look at (SRS-TRK-08)."""

from collections.abc import Sequence

from cuas.airspace import Zone, approach
from cuas.contracts import Cue, DwellRequest, ObjectClass, SensorKind, SensorSite, Track


def priority(track: Track, zones: Sequence[Zone]) -> float:
    """Highest for tracks that are close to the boundary in time and not yet identified."""
    coming = approach(zones, track.state)
    # Something not approaching still counts as though drifting in at 1 m/s.
    time_left = coming.distance_m / max(coming.closing_mps, 1.0)
    known = max(p for c, p in track.class_probabilities.items() if c is not ObjectClass.UNKNOWN)
    return (1.1 - known) / (10.0 + time_left)


def choose_cues(
    sites: Sequence[SensorSite], zones: Sequence[Zone], tracks: Sequence[Track]
) -> list[Cue]:
    """Point every camera at the track with the highest priority."""
    if not tracks:
        return []
    best = max(tracks, key=lambda t: (priority(t, zones), -t.track_id))
    return [
        Cue(sensor_id=site.sensor_id, track_id=best.track_id, time=best.time, state=best.state)
        for site in sites
        if site.sensor_kind is SensorKind.EO_IR
    ]


class DwellPlanner:
    """Asks for long radar dwells, sharing them out so that no track waits for ever."""

    WAIT_S = 10.0  # waiting longer than this adds nothing more

    def __init__(self, sites: Sequence[SensorSite], zones: Sequence[Zone]) -> None:
        self._zones = zones
        self._radars = [s.sensor_id for s in sites if s.sensor_kind is SensorKind.RADAR]
        self._last: dict[int, float] = {}

    def done(self, track_id: int, time: float) -> None:
        """Record that a track was examined."""
        self._last[track_id] = time

    def requests(self, tracks: Sequence[Track]) -> list[DwellRequest]:
        return [
            DwellRequest(
                sensor_id=radar,
                track_id=t.track_id,
                time=t.time,
                state=t.state,
                priority=priority(t, self._zones)
                * min(t.time - self._last.get(t.track_id, -self.WAIT_S), self.WAIT_S),
            )
            for radar in self._radars
            for t in tracks
        ]
