"""Follows several targets among false alarms using radar plots.

Each scan, plots are paired with tracks by the cheapest overall assignment
("global nearest neighbour"). This is the simple radar-only system of Phases 1 and 2,
kept as the baseline that sensor fusion has to beat (see ``fusion.py``).
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import linear_sum_assignment

from cuas.contracts import (
    ObjectClass,
    Plot,
    SensorHealth,
    SensorKind,
    SensorSite,
    SensorStatus,
    Track,
    TrackStatus,
)
from cuas.detect.ekf import Estimate, Innovation, initiate, innovate, predict, update
from cuas.geometry import Array

_FORBIDDEN = 1e9


@dataclass(frozen=True)
class TrackerSettings:
    acceleration_density: float = 1.0  # m^2/s^3; allows for gentle manoeuvre
    cross_speed_sigma: float = 20.0  # m/s; unknown speed across the line of sight
    gate: float = 18.47  # chi-square, 4 degrees of freedom, 99.9%
    confirm_hits: int = 4  # plots needed ...
    confirm_window: int = 5  # ... within this many scans
    drop_after_s: float = 5.0  # confirmed tracks, without an update


class NearestNeighbourTracker:
    """Every unexplained plot starts a tentative track; 4 hits in 5 scans confirm it.

    Plots measured before the current estimate are discarded.
    """

    def __init__(
        self, sites: Sequence[SensorSite], settings: TrackerSettings | None = None
    ) -> None:
        self._sites = {site.sensor_id: np.array(site.position) for site in sites}
        self._settings = settings or TrackerSettings()
        self._time = -np.inf
        self._next_id = 1
        # One row per track. An id of 0 means tentative.
        self._mean = np.zeros((0, 6))
        self._covariance = np.zeros((0, 6, 6))
        self._ids: NDArray[np.int64] = np.zeros(0, dtype=np.int64)
        self._hits: NDArray[np.bool_] = np.zeros((0, self._settings.confirm_window), dtype=np.bool_)
        self._scans: NDArray[np.int64] = np.zeros(0, dtype=np.int64)
        self._updated = np.zeros(0)
        self._sensor_ids: list[str] = []

    def receive(self, status: SensorStatus, plots: Sequence[Plot]) -> None:
        """Accept a report. Only radar is used."""
        if status.sensor_kind is SensorKind.RADAR and status.health is not SensorHealth.FAILED:
            self.process(status.sensor_id, status.measured_at, plots)

    def advance(self, now: float) -> None:
        """Nothing to do: reports are used as soon as they arrive."""

    def process(self, sensor_id: str, measured_at: float, plots: Sequence[Plot]) -> None:
        """Use one radar scan. An empty scan matters too: every track was missed."""
        if measured_at <= self._time:
            return
        self._advance(measured_at)
        sensor = self._sites[sensor_id]
        measurements = np.array([p.measurement for p in plots]).reshape(-1, 4)
        noises = np.array([p.covariance for p in plots]).reshape(-1, 4, 4)

        pairs = self._associate(measurements, noises, sensor)
        self._hits = np.roll(self._hits, -1, axis=1)
        self._hits[:, -1] = False
        self._scans += 1
        for track, plot in pairs:
            single = Estimate(self._mean[track], self._covariance[track])
            innovation = innovate(single, measurements[plot], noises[plot], sensor)
            updated = update(single, innovation, noises[plot])
            self._mean[track], self._covariance[track] = updated.mean, updated.covariance
            self._hits[track, -1] = True
            self._updated[track] = measured_at
            self._sensor_ids[track] = sensor_id
        self._confirm_and_prune()

        used = {plot for _, plot in pairs}
        spare = [i for i in range(len(plots)) if i not in used]
        self._start(measurements[spare], noises[spare], sensor, sensor_id)

    def tracks_at(self, time: float) -> list[Track]:
        """Confirmed tracks, predicted forward to ``time``."""
        live = np.flatnonzero(
            (self._ids > 0) & (time - self._updated <= self._settings.drop_after_s)
        )
        if len(live) == 0:
            return []
        estimate = predict(
            Estimate(self._mean[live], self._covariance[live]),
            time - self._time,
            self._settings.acceleration_density,
        )
        return [
            Track(
                track_id=int(self._ids[row]),
                time=time,
                status=TrackStatus.CONFIRMED,
                state=tuple(mean.tolist()),
                covariance=tuple(tuple(line) for line in covariance.tolist()),
                class_probabilities={c: float(c is ObjectClass.UNKNOWN) for c in ObjectClass},
                sensor_ids=(self._sensor_ids[row],),
            )
            for row, mean, covariance in zip(live, estimate.mean, estimate.covariance, strict=True)
        ]

    def _advance(self, time: float) -> None:
        if len(self._ids):
            estimate = predict(
                Estimate(self._mean, self._covariance),
                time - self._time,
                self._settings.acceleration_density,
            )
            self._mean, self._covariance = estimate.mean, estimate.covariance
        self._time = time
        # Drop expired tracks before pairing, or a late plot could revive one.
        self._keep(np.flatnonzero(self._time - self._updated <= self._settings.drop_after_s))

    def _associate(
        self, measurements: Array, noises: Array, sensor: Array
    ) -> list[tuple[int, int]]:
        """Confirmed tracks choose first, so false alarms cannot steal their plots."""
        if not len(self._ids) or not len(measurements):
            return []
        every_pair: Innovation = innovate(
            Estimate(self._mean[:, None], self._covariance[:, None]),
            measurements[None],
            noises[None],
            sensor,
        )
        distance = every_pair.distance_squared
        # The determinant term stops vague tracks from claiming plots that precise ones explain.
        cost = distance + np.linalg.slogdet(every_pair.covariance)[1]
        cost = np.where(distance <= self._settings.gate, cost, _FORBIDDEN)

        pairs: list[tuple[int, int]] = []
        free = np.arange(len(measurements))
        for group in (np.flatnonzero(self._ids > 0), np.flatnonzero(self._ids == 0)):
            rows, columns = linear_sum_assignment(cost[np.ix_(group, free)])
            chosen = [
                (int(group[r]), int(free[c]))
                for r, c in zip(rows, columns, strict=True)
                if cost[group[r], free[c]] < _FORBIDDEN
            ]
            pairs += chosen
            free = np.setdiff1d(free, [plot for _, plot in chosen])
        return pairs

    def _confirm_and_prune(self) -> None:
        s = self._settings
        hits = self._hits.sum(axis=1)
        for row in np.flatnonzero((self._ids == 0) & (hits >= s.confirm_hits)):
            self._ids[row] = self._next_id
            self._next_id += 1
        confirmed = self._ids > 0
        misses = np.minimum(self._scans, s.confirm_window) - hits
        # Two misses cannot confirm in this window; a third means the start was probably false.
        hopeful = misses <= s.confirm_window - s.confirm_hits + 1
        self._keep(np.flatnonzero(confirmed | hopeful))

    def _keep(self, rows: NDArray[np.int64]) -> None:
        self._mean, self._covariance = self._mean[rows], self._covariance[rows]
        self._ids, self._hits, self._scans = self._ids[rows], self._hits[rows], self._scans[rows]
        self._updated = self._updated[rows]
        self._sensor_ids = [self._sensor_ids[row] for row in rows]

    def _start(self, measurements: Array, noises: Array, sensor: Array, sensor_id: str) -> None:
        n = len(measurements)
        if n == 0:
            return
        new = [
            initiate(z, r, sensor, self._settings.cross_speed_sigma)
            for z, r in zip(measurements, noises, strict=True)
        ]
        hits = np.zeros((n, self._settings.confirm_window), dtype=np.bool_)
        hits[:, -1] = True
        self._mean = np.concatenate([self._mean, [e.mean for e in new]])
        self._covariance = np.concatenate([self._covariance, [e.covariance for e in new]])
        self._ids = np.concatenate([self._ids, np.zeros(n, dtype=np.int64)])
        self._hits = np.concatenate([self._hits, hits])
        self._scans = np.concatenate([self._scans, np.ones(n, dtype=np.int64)])
        self._updated = np.concatenate([self._updated, np.full(n, self._time)])
        self._sensor_ids += [sensor_id] * n
