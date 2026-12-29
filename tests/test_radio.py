import math

import pytest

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
from cuas.detect.classifier import Classifier, Evidence
from cuas.detect.radio import RadioEvidence

SITE = SensorSite(
    sensor_id="rf", sensor_kind=SensorKind.RF, position=(0, 0, 10), coverage_m=5000, period_s=0.5
)
SIGMA = math.radians(1.5)


def track(time: float, x: float = 0.0, number: int = 1) -> Track:
    return Track(
        track_id=number,
        time=time,
        status=TrackStatus.CONFIRMED,
        state=(x, 2500, 100, 0, 0, 0),
        covariance=tuple(tuple(25.0 * (i == j) for j in range(6)) for i in range(6)),
        class_probabilities={c: float(c is ObjectClass.UNKNOWN) for c in ObjectClass},
        sensor_ids=("radar",),
    )


def report(
    time: float, *bearings: float, health: SensorHealth = SensorHealth.OK
) -> tuple[SensorStatus, list[Plot]]:
    status = SensorStatus(
        sensor_id="rf",
        sensor_kind=SensorKind.RF,
        measured_at=time,
        arrived_at=time,
        health=health,
        coverage_m=5000,
    )
    plots = [
        Plot(
            sensor_id="rf",
            sensor_kind=SensorKind.RF,
            measured_at=time,
            arrived_at=time,
            measurement=(math.radians(b),),
            covariance=((SIGMA**2,),),
        )
        for b in bearings
    ]
    return status, plots


def after(seconds: int, *bearings: float, others: float = 0.0, every: int = 1) -> float:
    """Evidence about a track due north after hearing ``bearings`` in every so many reports."""
    evidence = RadioEvidence([SITE])
    for i in range(2 * seconds):
        evidence.receive(*report(i / 2, *(bearings if i % every == 0 else ())))
        if i % 2:
            beside = [track(i / 2, 60, number=2)] if others else []
            evidence.update([track(i / 2), *beside], [0.3, others][: 1 + len(beside)])
    return evidence.log_evidence(1)


@pytest.mark.req("SRS-CLS-02")
def test_a_steady_signal_points_to_a_drone() -> None:
    assert after(5, 0.5) > math.log(10)
    assert after(5, 40.0) < 0  # someone else, elsewhere


@pytest.mark.req("SRS-CLS-02")
def test_silence_proves_little() -> None:
    # However long it lasts, half of all drones would have been just as silent.
    assert math.log(0.5) - 0.01 <= after(60) < 0


@pytest.mark.req("SRS-CLS-02")
def test_a_router_in_the_same_direction_is_not_taken_for_a_drone() -> None:
    assert after(60, 0.5, every=50) < math.log(2)


@pytest.mark.req("SRS-CLS-02")
def test_a_known_drone_alongside_explains_the_signal() -> None:
    assert after(5, 0.5, others=0.95) < math.log(1.2)


def test_a_failed_receiver_says_nothing() -> None:
    evidence = RadioEvidence([SITE])
    for i in range(20):
        evidence.receive(*report(i / 2, health=SensorHealth.FAILED))
    evidence.update([track(10)], [0.3])
    assert evidence.log_evidence(1) == 0


def test_radio_is_used_only_when_asked_for() -> None:
    chances = {}
    for evidence in (Evidence.ALL, Evidence.BOTH):
        classifier = Classifier(evidence, [SITE])
        for i in range(10):
            classifier.hear(*report(i, 0.0))
            (seen,) = classifier.classify([track(i)])
        chances[evidence] = seen.class_probabilities[ObjectClass.DRONE]
    assert chances[Evidence.ALL] > chances[Evidence.BOTH] + 0.1
