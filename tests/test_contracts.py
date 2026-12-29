from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from cuas.contracts import (
    MEASUREMENT_AXES,
    ObjectClass,
    Plot,
    SensorKind,
    Track,
    TrackStatus,
)
from cuas.sim.truth import TruthState


def identity(size: int) -> tuple[tuple[float, ...], ...]:
    return tuple(tuple(row) for row in np.eye(size).tolist())


def plot(**changes: Any) -> Plot:
    size = len(MEASUREMENT_AXES[changes.get("sensor_kind", SensorKind.RADAR)])
    fields: dict[str, Any] = {
        "sensor_id": "s",
        "sensor_kind": SensorKind.RADAR,
        "measured_at": 1.0,
        "arrived_at": 1.1,
        "measurement": (1.0,) * size,
        "covariance": identity(size),
        "snr_db": 13.0,
    }
    return Plot(**(fields | changes))


def track(**changes: Any) -> Track:
    fields: dict[str, Any] = {
        "track_id": 1,
        "time": 1.0,
        "status": TrackStatus.CONFIRMED,
        "state": (0.0,) * 6,
        "covariance": identity(6),
        "existence": 0.9,
        "emission": 0.5,
        "class_probabilities": dict.fromkeys(ObjectClass, 0.25),
        "sensor_ids": ("s",),
    }
    return Track(**(fields | changes))


@pytest.mark.parametrize("kind", MEASUREMENT_AXES)
def test_plot_survives_serialisation(kind: SensorKind) -> None:
    original = plot(sensor_kind=kind)
    assert Plot.model_validate_json(original.model_dump_json()) == original


def test_track_survives_serialisation() -> None:
    assert Track.model_validate_json(track().model_dump_json()) == track()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"measurement": (1.0,)}, "must have 4 values"),
        ({"covariance": identity(3)}, "must be 4x4"),
        ({"arrived_at": 0.5}, "cannot arrive before"),
        ({"snr_db": float("nan")}, "finite"),
        ({"true_position": (0, 0, 0)}, "Extra inputs"),
    ],
)
def test_invalid_plot_is_rejected(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        plot(**changes)


@pytest.mark.parametrize(
    ("covariance", "message"),
    [
        (((1.0, 0.5), (0.0, 1.0)), "symmetric"),
        (((1.0, 2.0), (2.0, 1.0)), "positive definite"),
    ],
)
def test_invalid_covariance_is_rejected(covariance: Any, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        plot(sensor_kind=SensorKind.ACOUSTIC, covariance=covariance)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"existence": 1.2}, "less than or equal to 1"),
        ({"class_probabilities": {ObjectClass.DRONE: 1.0}}, "every class"),
        ({"class_probabilities": dict.fromkeys(ObjectClass, 0.5)}, "sum to 1"),
    ],
)
def test_invalid_track_is_rejected(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        track(**changes)


def test_truth_survives_serialisation() -> None:
    truth = TruthState(
        target_id="t",
        time=0.0,
        object_class=ObjectClass.BIRD,
        state=(0.0,) * 6,
        emitting=False,
        authorised=False,
    )
    assert TruthState.model_validate_json(truth.model_dump_json()) == truth


def test_messages_are_immutable() -> None:
    with pytest.raises(ValidationError, match="frozen"):
        setattr(plot(), "snr_db", 1.0)  # noqa: B010 (mypy rejects plain assignment)
