"""Follows one target using radar plots."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from cuas.contracts import ObjectClass, Plot, SensorKind, SensorSite, Track, TrackStatus
from cuas.detect.ekf import Estimate, initiate, innovate, predict, update


@dataclass(frozen=True)
class TrackerSettings:
    acceleration_density: float = 1.0  # m^2/s^3; allows for gentle manoeuvre
    cross_speed_sigma: float = 20.0  # m/s; unknown speed across the line of sight
    gate: float = 18.47  # chi-square, 4 degrees of freedom, 99.9%
    confirm_after: int = 3  # updates
    drop_after_s: float = 5.0  # without an update


@dataclass
class _Live:
    track_id: int
    estimate: Estimate
    time: float
    updates: int
    sensor_ids: tuple[str, ...]


class SingleTargetTracker:
    """Starts on the first radar plot, then keeps the plot nearest its prediction.

    One target only: plots from anything else are ignored while a track is live.
    Plots measured before the current estimate are discarded; ordering them
    properly is part of Phase 4 (SRS-TRK-04).
    """

    def __init__(
        self, sites: Sequence[SensorSite], settings: TrackerSettings | None = None
    ) -> None:
        self._sites = {site.sensor_id: np.array(site.position) for site in sites}
        self._settings = settings or TrackerSettings()
        self._live: _Live | None = None
        self._next_id = 1

    def process(self, plots: Sequence[Plot]) -> None:
        """Use the plots from one scan of one sensor."""
        usable = [plot for plot in plots if plot.sensor_kind is SensorKind.RADAR]
        if not usable:
            return
        self._drop_if_stale(usable[0].measured_at)
        if self._live is None:
            self._start(usable[0])
        elif usable[0].measured_at > self._live.time:
            self._advance(self._live, usable)

    def tracks_at(self, time: float) -> list[Track]:
        """Current tracks, predicted forward to ``time``."""
        self._drop_if_stale(time)
        if self._live is None:
            return []
        live = self._live
        estimate = predict(live.estimate, time - live.time, self._settings.acceleration_density)
        x, y, z, vx, vy, vz = estimate.mean.tolist()
        confirmed = live.updates >= self._settings.confirm_after
        return [
            Track(
                track_id=live.track_id,
                time=time,
                status=TrackStatus.CONFIRMED if confirmed else TrackStatus.TENTATIVE,
                state=(x, y, z, vx, vy, vz),
                covariance=tuple(tuple(row) for row in estimate.covariance.tolist()),
                class_probabilities={c: float(c is ObjectClass.UNKNOWN) for c in ObjectClass},
                sensor_ids=live.sensor_ids,
            )
        ]

    def _drop_if_stale(self, time: float) -> None:
        if self._live and time - self._live.time > self._settings.drop_after_s:
            self._live = None

    def _start(self, plot: Plot) -> None:
        estimate = initiate(
            np.array(plot.measurement),
            np.array(plot.covariance),
            self._sites[plot.sensor_id],
            self._settings.cross_speed_sigma,
        )
        self._live = _Live(self._next_id, estimate, plot.measured_at, 1, (plot.sensor_id,))
        self._next_id += 1

    def _advance(self, live: _Live, plots: Sequence[Plot]) -> None:
        time = plots[0].measured_at
        predicted = predict(live.estimate, time - live.time, self._settings.acceleration_density)
        candidates = [
            (
                innovate(
                    predicted,
                    np.array(plot.measurement),
                    np.array(plot.covariance),
                    self._sites[plot.sensor_id],
                ),
                plot,
            )
            for plot in plots
        ]
        innovation, plot = min(candidates, key=lambda pair: pair[0].distance_squared)
        if innovation.distance_squared > self._settings.gate:
            return
        live.estimate = update(predicted, innovation, np.array(plot.covariance))
        live.time = time
        live.updates += 1
        live.sensor_ids = (plot.sensor_id,)
