"""Checks broadcast identities against the tracks they claim to describe (SRS-THR-02).

A broadcast proves nothing by itself: anyone can send any identity and position. What
can be checked is whether something is really flying where the message says, and whether
the message came from that direction. Each report is one vote about one track, for or
against, and several votes are needed because any single one may be unlucky.
"""

import math
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from cuas.contracts import ObjectClass, RemoteIdReport, SensorSite, Track
from cuas.geometry import wrap_angle

CLAIM_SIGMA_M = (10.0, 10.0, 15.0)  # navigation error and up to a second of turning
CLAIM_GATE = 16.27  # 99.9% of a chi-square variable with three degrees of freedom
BEARING_GATE = 4.0  # standard deviations
VOTES = 3  # needed out of the last WINDOW
WINDOW = 5
MEMORY_S = 10.0  # older votes are forgotten


class Claim(StrEnum):
    NONE = "none"  # nothing heard from this track, or not enough yet
    CONSISTENT = "consistent"
    INCONSISTENT = "inconsistent"


@dataclass(frozen=True)
class Finding:
    claim: Claim = Claim.NONE
    claimed_id: str | None = None


@dataclass(frozen=True)
class _Vote:
    time: float
    claimed_id: str
    consistent: bool


class IdentityChecker:
    def __init__(self, sites: Sequence[SensorSite]) -> None:
        self._sites = {site.sensor_id: np.array(site.position) for site in sites}
        self._votes: dict[int, deque[_Vote]] = defaultdict(lambda: deque(maxlen=WINDOW))

    def observe(self, reports: Sequence[RemoteIdReport], tracks: Sequence[Track]) -> None:
        for report in reports:
            fits = [(track, *self._compare(report, track)) for track in tracks]
            same_direction = [fit for fit in fits if fit[1] <= BEARING_GATE]
            matching = [fit for fit in same_direction if fit[2] <= CLAIM_GATE]
            if matching:
                track = min(matching, key=lambda fit: fit[2])[0]
                self._vote(track, report, consistent=True)
                continue
            # Whoever sent this is not where it says. Blame the likeliest drone in that
            # direction, but not one whose own broadcasts are already in order.
            suspects = [
                track
                for track, _, _ in same_direction
                if self.finding(track.track_id, report.measured_at).claim is not Claim.CONSISTENT
            ]
            if suspects:
                worst = max(suspects, key=lambda t: t.class_probabilities[ObjectClass.DRONE])
                self._vote(worst, report, consistent=False)

    def finding(self, track_id: int, now: float) -> Finding:
        votes = [v for v in self._votes.get(track_id, ()) if now - v.time <= MEMORY_S]
        for consistent, claim in ((True, Claim.CONSISTENT), (False, Claim.INCONSISTENT)):
            agreeing = [v for v in votes if v.consistent is consistent]
            if len(agreeing) >= VOTES:
                return Finding(claim, agreeing[-1].claimed_id)
        return Finding()

    def forget(self, kept: set[int]) -> None:
        for track_id in set(self._votes) - kept:
            del self._votes[track_id]

    def _vote(self, track: Track, report: RemoteIdReport, *, consistent: bool) -> None:
        self._votes[track.track_id].append(_Vote(report.measured_at, report.claimed_id, consistent))

    def _compare(self, report: RemoteIdReport, track: Track) -> tuple[float, float]:
        """Disagreement in bearing, in standard deviations, and in position, squared."""
        state, covariance = np.array(track.state), np.array(track.covariance)[:3, :3]
        position = state[:3] + state[3:] * (report.measured_at - track.time)
        gap = position - report.claimed_position
        spread = covariance + np.diag(np.square(CLAIM_SIGMA_M))
        east, north, _ = position - self._sites[report.sensor_id]
        ground = max(math.hypot(east, north), 1.0)
        across = np.array([north, -east]) / ground**2
        sigma = math.sqrt(report.bearing_sigma**2 + across @ covariance[:2, :2] @ across)
        turn = abs(wrap_angle(math.atan2(east, north) - report.bearing))
        return turn / sigma, float(gap @ np.linalg.solve(spread, gap))
