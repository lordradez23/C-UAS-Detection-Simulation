"""Decides where the camera looks."""

import math
from collections.abc import Sequence

from cuas.contracts import Cue, SensorKind, SensorSite, Track


def choose_cues(sites: Sequence[SensorSite], tracks: Sequence[Track]) -> list[Cue]:
    """Point every camera at the confirmed track nearest the site centre.

    Deliberately simple. Phase 4 weighs classification uncertainty and time to
    boundary instead (SRS-TRK-08).
    """
    if not tracks:
        return []
    nearest = min(tracks, key=lambda t: (math.hypot(t.state[0], t.state[1]), t.track_id))
    return [
        Cue(
            sensor_id=site.sensor_id,
            track_id=nearest.track_id,
            time=nearest.time,
            state=nearest.state,
        )
        for site in sites
        if site.sensor_kind is SensorKind.EO_IR
    ]
