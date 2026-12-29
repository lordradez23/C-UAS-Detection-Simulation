"""Scores a recorded run. Reads only the recording, never the live system."""

import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from cuas.contracts import SCHEMA_VERSION, ObjectClass, Track, TrackStatus
from cuas.evaluate.gospa import gospa
from cuas.eventlog import read_events
from cuas.geometry import Array
from cuas.sim.truth import TruthState

GOSPA_CUTOFF_M = 100.0
GOSPA_ORDER = 2.0
ACCURACY_BAND_M = (1000.0, 2000.0)  # SRS-PRF-04


class ReportError(Exception):
    """The recording cannot be scored."""


@dataclass(frozen=True)
class Report:
    """Scores for confirmed tracks. None means there was nothing to measure."""

    scenario: str
    seed: int
    samples: int
    gospa_cutoff_m: float
    mean_gospa_m: float | None
    missed_fraction: float | None  # of target samples
    false_track_samples: int
    false_tracks: int  # distinct tracks never within the cutoff of a real object
    first_confirmed_s: float | None
    first_confirmed_range_m: float | None
    drone_continuity: float | None  # share of samples a drone is tracked, once first tracked
    drone_track_ids: float | None  # track numbers used per tracked drone; 1 is ideal
    horizontal_rmse_m: float | None
    horizontal_rmse_1_to_2_km_m: float | None
    drones_called_drones: float | None  # share of confirmed-track samples
    birds_called_drones: float | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

    def __str__(self) -> str:
        def show(value: float | None, unit: str) -> str:
            return "not measured" if value is None else f"{value:.1f} {unit}"

        missed = None if self.missed_fraction is None else 100 * self.missed_fraction
        held = None if self.drone_continuity is None else 100 * self.drone_continuity
        right, wrong = (
            None if share is None else 100 * share
            for share in (self.drones_called_drones, self.birds_called_drones)
        )
        return "\n".join(
            [
                f"mean GOSPA          {show(self.mean_gospa_m, 'm')} "
                f"(cutoff {self.gospa_cutoff_m:g} m, {self.samples} samples)",
                f"targets missed      {show(missed, '% of samples')}",
                f"false tracks        {self.false_tracks} ({self.false_track_samples} samples)",
                f"first confirmed     {show(self.first_confirmed_range_m, 'm')} "
                f"at {show(self.first_confirmed_s, 's')}",
                f"drone kept in track {show(held, '% after first confirmed')}",
                f"horizontal RMSE     {show(self.horizontal_rmse_m, 'm')}",
                f"  at 1 to 2 km      {show(self.horizontal_rmse_1_to_2_km_m, 'm')}",
                f"drones called drone {show(right, '% of samples')}",
                f"birds called drone  {show(wrong, '% of samples')}",
            ]
        )


def _positions(states: list[TruthState] | list[Track]) -> Array:
    return np.array([s.state[:3] for s in states], dtype=np.float64).reshape(-1, 3)


def _rmse(errors: list[float]) -> float | None:
    return math.sqrt(sum(e * e for e in errors) / len(errors)) if errors else None


def _share(answers: list[bool]) -> float | None:
    return sum(answers) / len(answers) if answers else None


def score(events_file: Path) -> Report:
    events = read_events(events_file)
    header = next(events, None)
    if header is None or header.get("type") != "header":
        raise ReportError(f"{events_file}: no header")
    if header["schema_version"] != SCHEMA_VERSION:
        raise ReportError(
            f"{events_file}: recorded in format {header['schema_version']}, "
            f"this version reads {SCHEMA_VERSION}"
        )

    truths: dict[float, list[TruthState]] = defaultdict(list)
    tracks: dict[float, list[Track]] = defaultdict(list)
    times: list[float] = []
    for event in events:
        if event["type"] == "sample":
            times.append(event["time"])
        elif event["type"] == "truth":
            truths[event["time"]].append(TruthState.model_validate(event))
        elif event["type"] == "track":
            track = Track.model_validate(event)
            if track.status is TrackStatus.CONFIRMED:
                tracks[track.time].append(track)

    distances: list[float] = []
    missed = false = 0
    errors: list[float] = []
    band_errors: list[float] = []
    first: tuple[float, float] | None = None
    seen: set[int] = set()
    genuine: set[int] = set()
    held: dict[str, list[bool]] = defaultdict(list)  # per drone, from its first tracked sample
    numbers: dict[str, set[int]] = defaultdict(set)
    called_drone: dict[ObjectClass, list[bool]] = defaultdict(list)
    for time in times:
        actual, estimated = _positions(truths[time]), _positions(tracks[time])
        result = gospa(actual, estimated, GOSPA_CUTOFF_M, GOSPA_ORDER)
        distances.append(result.distance)
        missed += result.missed
        false += result.false
        for truth, position in zip(truths[time], actual, strict=True):
            if truth.object_class is not ObjectClass.DRONE:
                continue
            gaps = np.linalg.norm(estimated - position, axis=1)
            close = len(gaps) > 0 and bool(np.min(gaps) < GOSPA_CUTOFF_M)
            if close:
                numbers[truth.target_id].add(tracks[time][int(np.argmin(gaps))].track_id)
            if close or truth.target_id in held:
                held[truth.target_id].append(close)
        seen.update(track.track_id for track in tracks[time])
        if len(actual) == 0 or len(estimated) == 0:
            continue
        # RMSE and range follow the nearest target; with several targets GOSPA is the fair score.
        for track, position in zip(tracks[time], estimated, strict=True):
            index = int(np.argmin(np.linalg.norm(actual - position, axis=1)))
            nearest = actual[index]
            if np.linalg.norm(nearest - position) >= GOSPA_CUTOFF_M:
                continue
            genuine.add(track.track_id)
            chances = track.class_probabilities
            called_drone[truths[time][index].object_class].append(
                max(chances, key=lambda c: chances[c]) is ObjectClass.DRONE
            )
            error = math.dist(position[:2], nearest[:2])
            ground_range = math.hypot(nearest[0], nearest[1])
            errors.append(error)
            if ACCURACY_BAND_M[0] <= ground_range <= ACCURACY_BAND_M[1]:
                band_errors.append(error)
            if first is None:
                first = (time, ground_range)

    kept = [tracked for samples in held.values() for tracked in samples]
    target_samples = sum(len(truths[time]) for time in times)
    return Report(
        scenario=header["scenario"]["name"],
        seed=header["scenario"]["seed"],
        samples=len(times),
        gospa_cutoff_m=GOSPA_CUTOFF_M,
        mean_gospa_m=float(np.mean(distances)) if distances else None,
        missed_fraction=missed / target_samples if target_samples else None,
        false_track_samples=false,
        false_tracks=len(seen - genuine),
        first_confirmed_s=first[0] if first else None,
        first_confirmed_range_m=first[1] if first else None,
        drone_continuity=_share(kept),
        drone_track_ids=float(np.mean([len(n) for n in numbers.values()])) if numbers else None,
        horizontal_rmse_m=_rmse(errors),
        horizontal_rmse_1_to_2_km_m=_rmse(band_errors),
        drones_called_drones=_share(called_drone[ObjectClass.DRONE]),
        birds_called_drones=_share(called_drone[ObjectClass.BIRD]),
    )
