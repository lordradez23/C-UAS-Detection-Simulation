"""Decides whether each track is an authorised drone, and how much of a threat it is.

The decision follows the table in SRS section 4.6 row by row. The threat score only
ranks what the operator should look at first; every part of it is reported.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from cuas.airspace import ApprovedFlight, Zone, ZoneKind, approach, zone_at
from cuas.contracts import (
    Assessment,
    Authorisation,
    ObjectClass,
    RemoteIdReport,
    SensorHealth,
    SensorKind,
    SensorSite,
    SensorStatus,
    Track,
    TrackStatus,
    Vector3,
)
from cuas.detect.identity import Claim, Finding, IdentityChecker


@dataclass(frozen=True)
class ThreatSettings:
    drone_probability: float = 0.6  # above which a track is treated as a drone ...
    not_drone_probability: float = 0.3  # ... until it falls below this
    patience_s: float = 5.0  # time a new track is given to be heard identifying itself

    # Shares of the score, adding up to 1.
    presence: float = 0.4
    zone: float = 0.3
    time: float = 0.2
    heading: float = 0.1
    urgent_s: float = 60.0  # time to the boundary at which urgency has fallen to 37%


ZONE_FACTOR = {ZoneKind.CRITICAL: 1.0, ZoneKind.WARNING: 0.6, ZoneKind.SURVEILLANCE: 0.3}
AUTHORISATION_FACTOR = {
    Authorisation.UNAUTHORISED: 1.0,
    Authorisation.UNDETERMINED: 0.6,
    Authorisation.AUTHORISED: 0.1,
}


def decide(
    is_drone: bool,
    finding: Finding,
    register: Sequence[ApprovedFlight],
    position: Vector3,
    time: float,
) -> tuple[Authorisation | None, str]:
    """The decision table of SRS section 4.6. The first matching row applies."""
    if not is_drone:
        return None, "not judged to be a drone"  # row 1
    if finding.claim is Claim.INCONSISTENT:
        return (  # row 2
            Authorisation.UNAUTHORISED,
            f"identity mismatch: claims to be {finding.claimed_id} but is not where it says",
        )
    if finding.claim is Claim.CONSISTENT:
        flight = next((f for f in register if f.id == finding.claimed_id), None)
        if flight is None:  # row 5
            return Authorisation.UNAUTHORISED, f"not registered: {finding.claimed_id}"
        if flight.covers(position, time):  # row 3
            return Authorisation.AUTHORISED, f"approved flight {flight.id}"
        return Authorisation.UNAUTHORISED, f"outside approval of {flight.id}"  # row 4
    volume = next((f for f in register if f.covers(position, time)), None)
    if volume is not None:  # row 6
        return (
            Authorisation.UNDETERMINED,
            f"no identity heard, but inside the volume approved for {volume.id}",
        )
    return Authorisation.UNAUTHORISED, "unidentified: no identity heard"  # row 7


class Assessor:
    """Judges every confirmed track. Call ``assess`` at regular intervals."""

    def __init__(
        self,
        sites: Sequence[SensorSite],
        zones: Sequence[Zone],
        register: Sequence[ApprovedFlight],
        settings: ThreatSettings | None = None,
    ) -> None:
        self._zones, self._register = zones, register
        self._settings = settings or ThreatSettings()
        self._checker = IdentityChecker(sites)
        self._reports: list[RemoteIdReport] = []
        self._drones: set[int] = set()
        self._first_seen: dict[int, float] = {}
        receivers = [s.sensor_id for s in sites if s.sensor_kind is SensorKind.REMOTE_ID]
        self._listening = dict.fromkeys(receivers, True)

    def receive(self, status: SensorStatus, reports: Sequence[RemoteIdReport]) -> None:
        if status.sensor_id in self._listening:
            self._listening[status.sensor_id] = status.health is not SensorHealth.FAILED
            self._reports += reports

    def assess(self, tracks: Sequence[Track]) -> list[Assessment]:
        tracks = [track for track in tracks if track.status is TrackStatus.CONFIRMED]
        self._checker.observe(self._reports, tracks)
        self._reports = []
        for track in tracks:
            self._first_seen.setdefault(track.track_id, track.time)
        return [self._judge(track) for track in tracks]

    def forget(self, kept: set[int]) -> None:
        """Discard what is remembered about every track not in ``kept``."""
        self._checker.forget(kept)
        self._drones &= kept
        self._first_seen = {i: t for i, t in self._first_seen.items() if i in kept}

    def _judge(self, track: Track) -> Assessment:
        s = self._settings
        chance = track.class_probabilities[ObjectClass.DRONE]
        if chance >= s.drone_probability:
            self._drones.add(track.track_id)
        elif chance < s.not_drone_probability:
            self._drones.discard(track.track_id)

        position = track.state[:3]
        finding = self._checker.finding(track.track_id, track.time)
        authorisation, reason = decide(
            track.track_id in self._drones, finding, self._register, position, track.time
        )
        if authorisation is Authorisation.UNAUTHORISED and finding.claim is Claim.NONE:
            if not any(self._listening.values()):
                reason += "; no identity receiver is working"
            elif track.time - self._first_seen[track.track_id] < s.patience_s:
                authorisation = Authorisation.UNDETERMINED
                reason = "waiting to hear an identity"

        zone = zone_at(self._zones, position)
        coming = approach(self._zones, track.state)
        speed = math.hypot(*track.state[3:5])
        factors = {
            "presence": 1.0,
            "zone": ZONE_FACTOR[zone.kind] if zone else 0.0,
            "time": 0.0 if coming.time_s is None else math.exp(-coming.time_s / s.urgent_s),
            "heading": 1.0
            if coming.distance_m == 0
            else max(coming.closing_mps, 0.0) / max(speed, 1.0),
        }
        shares = {"presence": s.presence, "zone": s.zone, "time": s.time, "heading": s.heading}
        # A track not judged to be a drone keeps full weight here: its low probability
        # of being one already makes its score small.
        weight = chance * (1.0 if authorisation is None else AUTHORISATION_FACTOR[authorisation])
        parts = {name: weight * shares[name] * value for name, value in factors.items()}
        return Assessment(
            track_id=track.track_id,
            time=track.time,
            drone_probability=chance,
            authorisation=authorisation,
            reason=reason,
            claimed_id=finding.claimed_id,
            zone_id=zone.id if zone else None,
            time_to_boundary_s=coming.time_s,
            score=min(sum(parts.values()), 1.0),
            contributions=parts,
        )
