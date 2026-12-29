"""Combines every sensor into one set of tracks.

Each track carries, besides its three motion estimates:

* existence: the probability that it is a real object;
* emission: the probability that, if real, it is transmitting.

Every report updates every track, including reports that detected nothing. A miss lowers
existence only as far as the sensor was expected to see the target, judged for each
motion model separately. So a radar miss barely harms a track that may be hovering, and
instead makes hovering more likely, because the radar cannot see a hovering drone.

RF silence gets the same treatment: with emission modelling on, repeated silence first
lowers the emission probability and then stops counting against existence. This is the
project's proposed contribution (SRS appendix A.6).
"""

import heapq
from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from cuas.contracts import (
    CoverageReport,
    ObjectClass,
    Plot,
    SensorHealth,
    SensorKind,
    SensorSite,
    SensorStatus,
    Track,
    TrackStatus,
)
from cuas.detect import motion
from cuas.detect.association import joint_probabilities, nearest_probabilities
from cuas.detect.ekf import Estimate, Innovation, initiate, update
from cuas.detect.sensing import BELIEFS, Belief, believe
from cuas.geometry import Array, wrap_angle
from cuas.terrain import Terrain, is_blocked

IntArray = NDArray[np.int64]


class Association(StrEnum):
    JPDA = "jpda"
    NEAREST = "nearest"


class RfSilence(StrEnum):
    """What it means when a drone is not heard."""

    EMISSION = "emission"  # it may have stopped transmitting; estimate whether it has
    ABSENCE = "absence"  # it is probably not there (conventional fusion)
    IGNORED = "ignored"  # nothing at all


@dataclass(frozen=True)
class FusionSettings:
    association: Association = Association.JPDA
    rf_silence: RfSilence = RfSilence.EMISSION
    sensors: tuple[str, ...] | None = None  # ids to use; all of them if None
    succession: bool = True  # let a new track take over from one the radar has lost
    buffer_s: float = 0.2  # how long to wait for late reports before using a moment's data

    gate_sigma: float = 6.0  # quick test on each axis, before the exact one
    gate: float = 25.0  # squared Mahalanobis distance
    cross_speed_sigma: float = 20.0
    climb_speed_sigma: float = 4.0  # radar measures height poorly, so assume modest climbs
    new_objects_per_scan: float = 0.05
    start_rate: float = 1 / 300  # silent drones that begin transmitting, per second
    stop_rate: float = 1 / 300
    lifetime_s: float = 100.0  # how long objects typically stay
    forget_after_s: float = 15.0  # without a detection by any sensor

    confirm_hits: int = 4  # scans that can start tracks (radar) ...
    confirm_window: int = 5
    confirm_existence: float = 0.9
    show_existence: float = 0.5  # confirmed tracks below this are kept but not reported
    succession_speed_mps: float = 30.0  # the fastest that drone is assumed to have flown
    succession_bearing_deg: float = 5.0
    drop_existence: float = 0.05
    max_existence: float = 0.999
    show_position_sigma_m: float = 100.0  # vaguer than this is no use to an operator
    max_position_sigma_m: float = 300.0


@dataclass(frozen=True)
class _Tracks:
    """One row per track. An id of 0 means tentative."""

    mean: Array  # (n, 3, 6)
    covariance: Array  # (n, 3, 6, 6)
    weights: Array  # (n, 3) probability of each kind of motion
    existence: Array
    emission: Array
    ids: IntArray
    hits: NDArray[np.bool_]  # (n, window) most recent last
    scans: IntArray
    seen: Array  # (n, sensors) when each sensor last detected it

    def __len__(self) -> int:
        return len(self.ids)

    def keep(self, rows: IntArray | NDArray[np.bool_]) -> "_Tracks":
        return _Tracks(**{name: value[rows] for name, value in vars(self).items()})

    def join(self, other: "_Tracks") -> "_Tracks":
        mine, theirs = vars(self), vars(other)
        return _Tracks(**{name: np.concatenate([mine[name], theirs[name]]) for name in mine})


class FusionTracker:
    def __init__(
        self,
        sites: Sequence[SensorSite],
        settings: FusionSettings | None = None,
        terrain: Terrain | None = None,
    ) -> None:
        """``terrain`` is the survey of the site, which tells the tracker its blind spots."""
        self._terrain = terrain or Terrain()
        self._settings = s = settings or FusionSettings()
        known = {site.sensor_id for site in sites}
        if s.sensors is not None and not set(s.sensors) <= known:
            raise ValueError(f"unknown sensor: {', '.join(sorted(set(s.sensors) - known))}")
        chosen = [site for site in sites if s.sensors is None or site.sensor_id in s.sensors]
        used = [site for site in chosen if site.sensor_kind in BELIEFS]
        self._sites = {site.sensor_id: site for site in used}
        self._beliefs: dict[str, Belief] = {site.sensor_id: believe(site) for site in used}
        self._column = {site.sensor_id: i for i, site in enumerate(used)}
        self._waiting: list[tuple[float, str, int, SensorStatus, tuple[Plot, ...]]] = []
        self._received = 0
        self._last_working = {site.sensor_id: 0.0 for site in used}
        self._time = 0.0
        self._next_id = 1
        self.late_reports = 0
        self._tracks = _Tracks(
            mean=np.zeros((0, 3, 6)),
            covariance=np.zeros((0, 3, 6, 6)),
            weights=np.zeros((0, 3)),
            existence=np.zeros(0),
            emission=np.zeros(0),
            ids=np.zeros(0, dtype=np.int64),
            hits=np.zeros((0, s.confirm_window), dtype=np.bool_),
            scans=np.zeros(0, dtype=np.int64),
            seen=np.zeros((0, len(used))),
        )

    # Input

    def receive(self, status: SensorStatus, plots: Sequence[Plot]) -> None:
        """Accept a report. It is used once late reports have had time to arrive."""
        if status.sensor_id not in self._sites or status.health is SensorHealth.FAILED:
            return  # A failed sensor's silence says nothing about targets.
        self._last_working[status.sensor_id] = status.arrived_at
        if status.measured_at < self._time:
            self.late_reports += 1
            return
        self._received += 1
        entry = (status.measured_at, status.sensor_id, self._received, status, tuple(plots))
        heapq.heappush(self._waiting, entry)

    def set_rf_silence(self, meaning: RfSilence) -> None:
        """Change how silence is treated from now on. Existing tracks are kept."""
        self._settings = replace(self._settings, rf_silence=meaning)

    def advance(self, now: float) -> None:
        """Use every waiting report measured long enough ago, in the order measured."""
        while self._waiting and self._waiting[0][0] <= now - self._settings.buffer_s + 1e-9:
            _, _, _, status, plots = heapq.heappop(self._waiting)
            self._move_to(status.measured_at)
            self._use(status, plots)

    # Output

    def tracks_at(self, time: float) -> list[Track]:
        """Confirmed tracks that probably exist, predicted forward to ``time``."""
        s = self._settings
        ahead = _predicted(self._tracks, time - self._time, s)
        shown = ahead.keep((ahead.ids > 0) & (ahead.existence >= s.show_existence))
        if not len(shown):
            return []
        mean, covariance = motion.combine(shown.mean, shown.covariance, shown.weights)
        clear = np.sqrt(np.einsum("nii->n", covariance[:, :3, :3])) <= s.show_position_sigma_m
        names = list(self._column)
        return [
            Track(
                track_id=int(shown.ids[row]),
                time=time,
                status=TrackStatus.CONFIRMED,
                state=tuple(mean[row].tolist()),
                covariance=tuple(tuple(line) for line in covariance[row].tolist()),
                existence=float(shown.existence[row]),
                emission=float(shown.emission[row]),
                class_probabilities={c: float(c is ObjectClass.UNKNOWN) for c in ObjectClass},
                sensor_ids=tuple(
                    name
                    for name, seen in zip(names, shown.seen[row], strict=True)
                    if time - seen <= 3.0
                ),
            )
            for row in np.argsort(shown.ids)
            if clear[row]
        ]

    def coverage_at(self, time: float) -> CoverageReport:
        """Which sensors are contributing, and how far out a new target can be found."""
        working: list[str] = []
        lost: list[str] = []
        for name, site in self._sites.items():
            patience = 3 * site.period_s + 1.0
            healthy = time - self._last_working[name] <= patience
            (working if healthy else lost).append(name)
        reach = [
            self._sites[name].coverage_m for name in working if self._beliefs[name].can_start_tracks
        ]
        return CoverageReport(
            time=time,
            working=tuple(working),
            lost=tuple(lost),
            detection_range_m=max(reach, default=0.0),
        )

    # Working

    def _move_to(self, time: float) -> None:
        self._tracks = _predicted(self._tracks, time - self._time, self._settings)
        self._time = time

    def _use(self, status: SensorStatus, plots: tuple[Plot, ...]) -> None:
        belief, kind = self._beliefs[status.sensor_id], status.sensor_kind
        size = len(belief.view(np.zeros((1, 6)) + 1e3, np.eye(6)[None]).expected[0])
        measured = np.array([p.measurement for p in plots]).reshape(-1, size)
        noise = np.array([p.covariance for p in plots]).reshape(-1, size, size)
        density = belief.false_density(measured, status.pointing)

        claimed = np.zeros(len(plots))
        if len(self._tracks):
            claimed = self._weigh(status, belief, measured, noise, density)
        if belief.can_start_tracks:
            self._confirm()
            if kind is SensorKind.RADAR:
                self._start(status.sensor_id, measured, noise, density, 1 - claimed)
        t, s = self._tracks, self._settings
        sigma = np.sqrt(np.einsum("nm,nmii->n", t.weights, t.covariance[:, :, :3, :3]))
        confirmed = (t.ids > 0) & (t.existence >= s.drop_existence)
        recent = self._time - t.seen.max(axis=1) <= s.forget_after_s
        plausible = (sigma <= s.max_position_sigma_m) & recent
        self._tracks = t.keep((confirmed | (t.ids == 0)) & plausible)

    def _weigh(
        self, status: SensorStatus, belief: Belief, measured: Array, noise: Array, density: Array
    ) -> Array:
        """Update every track with one report. Returns how surely each plot was explained."""
        s, t = self._settings, self._tracks
        n, count = len(t), len(measured)
        view = belief.view(t.mean, t.covariance)
        pd = belief.detection_probability(view, status.pointing)
        pd = pd * self._visibility(self._sites[status.sensor_id], belief)[:, None]
        missable = pd
        if status.sensor_kind is SensorKind.RF:
            if s.rf_silence is RfSilence.EMISSION:
                pd = missable = pd * t.emission[:, None]
            elif s.rf_silence is RfSilence.IGNORED:
                missable = np.zeros_like(pd)

        # Pairs that pass a quick test on each axis under at least one motion model.
        residual = measured[None, None] - view.expected[:, :, None]
        axis = belief.azimuth_axis
        residual[..., axis] = wrap_angle(residual[..., axis])
        variance = np.diagonal(view.spread, axis1=-2, axis2=-1)[:, :, None] + np.diagonal(
            noise, axis1=-2, axis2=-1
        )
        near = np.all(residual**2 <= s.gate_sigma**2 * variance, axis=-1).any(axis=1)
        row, plot = np.nonzero(near)

        jacobian = view.jacobian[row]
        innovation = Innovation(
            np.moveaxis(residual, 2, 1)[row, plot],
            view.spread[row] + noise[plot][:, None],
            jacobian,
        )
        distance = innovation.distance_squared
        log_determinant = np.linalg.slogdet(2 * np.pi * innovation.covariance)[1]
        likelihood = np.exp(-(distance + log_determinant) / 2) * (distance <= s.gate)
        # Joint probability of each motion model and "detected as this plot", over false.
        found = t.weights[row] * pd[row] * likelihood / density[plot][:, None]
        missed = t.weights * (1 - missable)
        found_total, missed_total = found.sum(axis=1), missed.sum(axis=1)

        unseen = (1 - t.existence) + t.existence * missed_total
        ratios = np.zeros((n, count))
        ratios[row, plot] = t.existence[row] * found_total / unseen[row]
        associate = (
            joint_probabilities if s.association is Association.JPDA else nearest_probabilities
        )
        probability = associate(ratios)
        nothing = np.maximum(1 - probability.sum(axis=1), 0.0)

        # Posterior weight of every (motion model, explanation) combination.
        missed_but_real = nothing * t.existence * missed_total / unseen
        stay = missed_but_real[:, None] * missed / missed_total[:, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            share = np.where(found_total[:, None] > 0, found / found_total[:, None], 0.0)
        move = probability[row, plot][:, None] * share
        existence = (1 - nothing) + missed_but_real

        prior = Estimate(t.mean[row], t.covariance[row])
        moved = update(prior, innovation, noise[plot][:, None])
        mean, covariance, total = _mix(t, row, stay, move, moved)

        emission = t.emission
        if status.sensor_kind is SensorKind.RF and s.rf_silence is RfSilence.EMISSION:
            # Heard means transmitting. Not heard leaves the share that would have been missed.
            hearing = np.einsum("nm,nm->n", t.weights, pd) / np.maximum(t.emission, 1e-9)
            quiet = t.emission * (1 - hearing) / (1 - t.emission * hearing)
            emission = ((1 - nothing) + missed_but_real * quiet) / existence

        hit = probability.sum(axis=1) > 0.5
        seen = t.seen.copy()
        seen[hit, self._column[status.sensor_id]] = self._time
        hits, scans = t.hits, t.scans
        if belief.can_start_tracks:
            hits, scans = np.column_stack([t.hits[:, 1:], hit]), t.scans + 1
        self._tracks = replace(
            t,
            mean=mean,
            covariance=covariance,
            weights=total / existence[:, None],
            existence=np.minimum(existence, s.max_existence),
            emission=emission,
            hits=hits,
            scans=scans,
            seen=seen,
        )
        return np.asarray(probability.sum(axis=0), dtype=np.float64)

    def _visibility(self, site: SensorSite, belief: Belief) -> Array:
        """Factor on detection probability for tracks that should be behind something."""
        t = self._tracks
        factor = np.ones(len(t))
        if self._terrain == Terrain():
            return factor
        for row in np.flatnonzero(t.ids > 0):
            x, y, z = np.einsum("m,mi->i", t.weights[row], t.mean[row])[:3].tolist()
            if is_blocked(self._terrain, site.position, (x, y, z)):
                factor[row] = belief.through_obstacles
        return factor

    def _confirm(self) -> None:
        """Promote convincing tracks, abandon hopeless ones and remove duplicates."""
        s, t = self._settings, self._tracks
        hits = t.hits.sum(axis=1)
        ready = (t.ids == 0) & (hits >= s.confirm_hits) & (t.existence >= s.confirm_existence)
        t = self._succeed(np.flatnonzero(ready)) if s.succession else t
        ids = t.ids.copy()
        for row in np.flatnonzero(ready & (ids == 0)):
            ids[row] = self._next_id
            self._next_id += 1
        misses = np.minimum(t.scans, s.confirm_window) - hits
        hopeful = misses <= s.confirm_window - s.confirm_hits + 1
        t = replace(t, ids=ids).keep((ids > 0) | (hopeful & (ids == 0)))
        self._tracks = t.keep(~_duplicates(t))

    def _succeed(self, ready: IntArray) -> _Tracks:
        """Let a track about to be confirmed continue one that only the radio still holds.

        A drone that turns sharply can escape its track and start a new one. The old track
        would then live on as a hovering drone, which the radar cannot see, fed by the
        radio bearing of the drone that left it. Both are taken for one drone if

        * the radar lost the old one lately, and never saw both in one scan;
        * the drone could have flown from one to the other since;
        * both lie in the direction in which the drone is being heard.

        The old number and what is known of its transmissions pass to the new track.
        """
        s, t = self._settings, self._tracks
        if not len(ready):
            return t
        radar = [self._column[k] for k, b in self._beliefs.items() if b.can_start_tracks]
        radio = [k for k, site in self._sites.items() if site.sensor_kind is SensorKind.RF]
        if not radio:
            return t
        heard = self._time - t.seen[:, [self._column[k] for k in radio]].max(axis=1) <= 3.0
        gone = self._time - t.seen[:, radar].max(axis=1)
        place = np.einsum("nm,nmi->ni", t.weights, t.mean)[:, :3]
        away = place - np.array(self._sites[radio[0]].position)
        bearing = np.arctan2(away[:, 0], away[:, 1])
        ids, emission, seen = t.ids.copy(), t.emission.copy(), t.seen.copy()
        for new in ready:
            distance = np.linalg.norm(place - place[new], axis=1)
            turn = np.abs(wrap_angle(bearing - bearing[new]))
            lost = np.flatnonzero(
                (ids > 0)
                & heard
                & (gone <= s.forget_after_s)
                & ~(t.hits & t.hits[new]).any(axis=1)
                & (distance <= s.succession_speed_mps * gone)
                & (turn <= np.radians(s.succession_bearing_deg))
            )
            if len(lost):
                old = lost[np.argmin(distance[lost])]
                ids[new], emission[new] = ids[old], t.emission[old]
                seen[new] = np.maximum(seen[new], seen[old])
                ids[old] = -1  # removed by the caller
        return replace(t, ids=ids, emission=emission, seen=seen)

    def _start(
        self, sensor_id: str, measured: Array, noise: Array, density: Array, unexplained: Array
    ) -> None:
        """Start a tentative track from every plot no existing track accounts for."""
        s = self._settings
        rows = np.flatnonzero(unexplained > 0.5)
        if len(rows) == 0:
            return
        position = np.array(self._sites[sensor_id].position)
        first = [
            _level(initiate(z, r, position, s.cross_speed_sigma), s.climb_speed_sigma)
            for z, r in zip(measured[rows], noise[rows], strict=True)
        ]
        # The rarer false plots are here, the likelier this one is real.
        volume = self._sites[sensor_id].coverage_m * 2 * np.pi * (np.pi / 6) * 160
        real = s.new_objects_per_scan / volume
        n = len(rows)
        seen = np.full((n, len(self._sites)), -np.inf)
        seen[:, self._column[sensor_id]] = self._time
        hits = np.zeros((n, s.confirm_window), dtype=np.bool_)
        hits[:, -1] = True
        self._tracks = self._tracks.join(
            _Tracks(
                mean=np.repeat(np.array([e.mean for e in first])[:, None], 3, axis=1),
                covariance=np.repeat(np.array([e.covariance for e in first])[:, None], 3, axis=1),
                weights=np.tile(motion.INITIAL_WEIGHTS, (n, 1)),
                existence=unexplained[rows] * real / (real + density[rows]),
                emission=np.full(n, 0.5),
                ids=np.zeros(n, dtype=np.int64),
                hits=hits,
                scans=np.ones(n, dtype=np.int64),
                seen=seen,
            )
        )


def _predicted(tracks: _Tracks, dt: float, s: FusionSettings) -> _Tracks:
    if dt <= 0 or not len(tracks):
        return tracks
    mean, covariance, weights = motion.predict(tracks.mean, tracks.covariance, tracks.weights, dt)
    switching = s.start_rate + s.stop_rate
    settled = s.start_rate / switching
    return replace(
        tracks,
        mean=mean,
        covariance=covariance,
        weights=weights,
        existence=tracks.existence * np.exp(-dt / s.lifetime_s),
        emission=settled + (tracks.emission - settled) * np.exp(-switching * dt),
    )


def _level(estimate: Estimate, sigma: float) -> Estimate:
    """Narrow a new estimate with the expectation that climb rate is near zero."""
    column = estimate.covariance[:, 5]
    gain = column / (column[5] + sigma**2)
    mean = estimate.mean - gain * estimate.mean[5]
    return Estimate(mean, estimate.covariance - np.outer(gain, column))


def _mix(
    t: _Tracks, row: IntArray, stay: Array, move: Array, moved: Estimate
) -> tuple[Array, Array, Array]:
    """Merge "missed" and "detected as plot j" outcomes into one estimate per motion model."""
    total = stay.copy()
    np.add.at(total, row, move)
    safe = np.maximum(total, 1e-300)
    mean = stay[..., None] * t.mean
    np.add.at(mean, row, move[..., None] * moved.mean)
    mean = mean / safe[..., None]

    offset = t.mean - mean
    covariance = stay[..., None, None] * (
        t.covariance + offset[..., :, None] * offset[..., None, :]
    )
    offset = moved.mean - mean[row]
    spread = moved.covariance + offset[..., :, None] * offset[..., None, :]
    np.add.at(covariance, row, move[..., None, None] * spread)
    covariance = covariance / safe[..., None, None]

    # A motion model that has become impossible keeps its old estimate.
    dead = total < 1e-12
    mean[dead], covariance[dead] = t.mean[dead], t.covariance[dead]
    return mean, covariance, total


def _duplicates(t: _Tracks) -> NDArray[np.bool_]:
    """Later confirmed tracks that cannot be told apart from an earlier one."""
    drop = np.zeros(len(t), dtype=np.bool_)
    rows = np.flatnonzero(t.ids > 0)
    if len(rows) < 2:
        return drop
    rows = rows[np.argsort(t.ids[rows])]
    mean, covariance = motion.combine(t.mean[rows], t.covariance[rows], t.weights[rows])
    gap = mean[:, None] - mean[None]
    close = np.linalg.norm(gap[..., :3], axis=-1) < 20.0
    first, second = np.nonzero(np.triu(close, k=1))
    if len(first) == 0:
        return drop
    joint = covariance[first] + covariance[second]
    solved = np.linalg.solve(joint, gap[first, second][..., None])[..., 0]
    same = np.sum(gap[first, second] * solved, axis=-1) < 5.35  # median for six dimensions
    drop[rows[second[same]]] = True
    return drop
