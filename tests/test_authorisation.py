import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cuas.airspace import ApprovedFlight, Circle, Zone, ZoneKind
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
from cuas.detect.authorisation import Assessor, decide
from cuas.detect.identity import Claim, Finding, IdentityChecker

SITE = SensorSite(
    sensor_id="id",
    sensor_kind=SensorKind.REMOTE_ID,
    position=(0, 0, 10),
    coverage_m=5000,
    period_s=1,
)
ZONES = [
    Zone(id="core", kind=ZoneKind.CRITICAL, area=Circle(shape="circle", radius_m=500)),
    Zone(id="ring", kind=ZoneKind.WARNING, area=Circle(shape="circle", radius_m=1500)),
]
FIELD = Circle(shape="circle", centre=(0, 2000), radius_m=300)
REGISTER = [ApprovedFlight(id="SURVEY-1", area=FIELD, ceiling_m=120, end_s=100)]
INSIDE, OUTSIDE = (0.0, 2000.0, 80.0), (0.0, 1200.0, 80.0)
YES, NO, CHECK = Authorisation.AUTHORISED, Authorisation.UNAUTHORISED, Authorisation.UNDETERMINED


def track(
    position: Vector3 = INSIDE,
    time: float = 50.0,
    *,
    drone: float = 0.9,
    number: int = 1,
    velocity: Vector3 = (0, -10, 0),
    sigma: float = 5.0,
) -> Track:
    chances = {c: 0.0 for c in ObjectClass} | {ObjectClass.DRONE: drone}
    chances[ObjectClass.BIRD] = 1 - drone
    variance = [sigma**2] * 3 + [1.0] * 3
    return Track(
        track_id=number,
        time=time,
        status=TrackStatus.CONFIRMED,
        state=(*position, *velocity),
        covariance=tuple(
            tuple(v if i == j else 0.0 for j in range(6)) for i, v in enumerate(variance)
        ),
        class_probabilities=chances,
        sensor_ids=("radar",),
    )


def report(
    real: Vector3 = INSIDE,
    claimed: Vector3 | None = None,
    time: float = 50.0,
    name: str = "SURVEY-1",
) -> RemoteIdReport:
    """A message sent from ``real`` that claims to come from ``claimed``."""
    return RemoteIdReport(
        sensor_id="id",
        measured_at=time,
        arrived_at=time,
        claimed_id=name,
        claimed_position=claimed or real,
        claimed_velocity=(0, -10, 0),
        bearing=math.atan2(real[0], real[1]),
        bearing_sigma=math.radians(3),
    )


def status(time: float = 50.0, health: SensorHealth = SensorHealth.OK) -> SensorStatus:
    return SensorStatus(
        sensor_id="id",
        sensor_kind=SensorKind.REMOTE_ID,
        measured_at=time,
        arrived_at=time,
        health=health,
        coverage_m=5000,
    )


@pytest.mark.req("SRS-THR-01", "SRS-THR-03")
@pytest.mark.parametrize(
    ("is_drone", "claim", "name", "position", "time", "expected", "reason"),
    [
        # The rows of the decision table in SRS section 4.6, in order.
        (False, Claim.INCONSISTENT, "SURVEY-1", OUTSIDE, 50, None, "not judged"),
        (True, Claim.INCONSISTENT, "SURVEY-1", INSIDE, 50, NO, "identity mismatch"),
        (True, Claim.CONSISTENT, "SURVEY-1", INSIDE, 50, YES, "approved flight"),
        (True, Claim.CONSISTENT, "SURVEY-1", OUTSIDE, 50, NO, "outside approval"),
        (True, Claim.CONSISTENT, "SURVEY-1", INSIDE, 150, NO, "outside approval"),
        (True, Claim.CONSISTENT, "SURVEY-1", (0, 2000, 130), 50, NO, "outside approval"),
        (True, Claim.CONSISTENT, "OTHER", INSIDE, 50, NO, "not registered"),
        (True, Claim.NONE, None, INSIDE, 50, CHECK, "no identity heard, but inside"),
        (True, Claim.NONE, None, INSIDE, 150, NO, "unidentified"),
        (True, Claim.NONE, None, OUTSIDE, 50, NO, "unidentified"),
    ],
)
def test_every_row_of_the_decision_table(
    is_drone: bool,
    claim: Claim,
    name: str | None,
    position: Vector3,
    time: float,
    expected: Authorisation | None,
    reason: str,
) -> None:
    decision, why = decide(is_drone, Finding(claim, name), REGISTER, position, time)
    assert decision is expected
    assert why.startswith(reason)


@pytest.mark.req("SRS-THR-02")
@pytest.mark.parametrize(
    ("claimed", "expected"),
    [
        (INSIDE, Claim.CONSISTENT),
        ((10.0, 1990.0, 85.0), Claim.CONSISTENT),  # ordinary navigation error
        ((0.0, 1800.0, 80.0), Claim.INCONSISTENT),  # right direction, wrong distance
        ((900.0, 100.0, 80.0), Claim.INCONSISTENT),
    ],
)
def test_claims_are_checked_against_the_track(claimed: Vector3, expected: Claim) -> None:
    checker = IdentityChecker([SITE])
    for time in (47.0, 48.0):
        checker.observe(
            [report(claimed=claimed, time=time)], [track(time=time, velocity=(0, 0, 0))]
        )
        assert checker.finding(1, time).claim is Claim.NONE  # too few to say
    checker.observe([report(claimed=claimed, time=49)], [track(time=49, velocity=(0, 0, 0))])
    assert checker.finding(1, 49.0) == Finding(expected, "SURVEY-1")
    assert checker.finding(1, 60.0).claim is Claim.NONE  # old votes no longer count


@pytest.mark.req("SRS-THR-02")
def test_an_honest_drone_is_not_blamed_for_anothers_lie() -> None:
    """Both are in the same direction; the liar claims to be somewhere else entirely."""
    checker = IdentityChecker([SITE])
    honest = track(number=1, velocity=(0, 0, 0), drone=0.95)
    liar = track((0, 1000, 80), number=2, velocity=(0, 0, 0), drone=0.7)
    for _ in range(3):
        checker.observe([report()], [honest, liar])
    for _ in range(5):
        lie = report((0, 1000, 80), claimed=(2000, 0, 80), name="SURVEY-2")
        checker.observe([report(), lie], [honest, liar])
    assert checker.finding(1, 50.0) == Finding(Claim.CONSISTENT, "SURVEY-1")
    assert checker.finding(2, 50.0) == Finding(Claim.INCONSISTENT, "SURVEY-2")


@pytest.mark.req("SRS-THR-02")
def test_a_claim_from_the_wrong_direction_gives_no_cover() -> None:
    """Someone elsewhere broadcasts the true position of a silent intruder."""
    checker = IdentityChecker([SITE])
    for _ in range(5):
        elsewhere = report((2000, 0, 80), claimed=INSIDE)
        checker.observe([elsewhere], [track(velocity=(0, 0, 0))])
    assert checker.finding(1, 50.0).claim is Claim.NONE


def assess(assessor: Assessor, *tracks: Track) -> Assessment:
    (result,) = assessor.assess(tracks)
    return result


@pytest.mark.req("SRS-THR-03")
def test_a_new_track_gets_time_to_identify_itself() -> None:
    assessor = Assessor([SITE], ZONES, REGISTER)
    decisions = [
        assess(assessor, track(OUTSIDE, 50.0 + i, drone=0.99)).authorisation for i in range(7)
    ]
    assert decisions == [None, CHECK, CHECK, CHECK, CHECK, NO, NO]
    assessor.forget(set())
    assert assess(assessor, track(OUTSIDE, 60, drone=0.99)).authorisation is None


def test_a_failed_receiver_is_mentioned() -> None:
    assessor = Assessor([SITE], ZONES, REGISTER)
    assessor.receive(status(health=SensorHealth.FAILED), [])
    for time in range(50, 54):
        found = assess(assessor, track(OUTSIDE, time))
    assert (found.authorisation, "receiver" in found.reason) == (NO, True)


@pytest.mark.req("SRS-THR-03")
def test_wavering_probability_does_not_flip_the_decision() -> None:
    assessor = Assessor([SITE], ZONES, REGISTER)
    seen = []
    for time, chance in enumerate((0.5, 0.99, 0.99, 0.5, 0.35, 0.2, 0.7)):
        found = assess(assessor, track(OUTSIDE, 50.0 + time, drone=chance))
        seen.append(found.authorisation is not None)
    assert seen == [False, False, True, True, True, False, False]


@pytest.mark.req("SRS-THR-03")
@pytest.mark.parametrize(("chance", "seconds"), [(0.99, 2), (0.9, 3), (0.7, 8), (0.55, None)])
def test_the_less_sure_the_longer_it_must_last(chance: float, seconds: int | None) -> None:
    assessor = Assessor([SITE], ZONES, REGISTER)
    judged = [
        assess(assessor, track(OUTSIDE, 50.0 + i, drone=chance)).authorisation is not None
        for i in range(30)
    ]
    assert (judged.index(True) + 1 if any(judged) else None) == seconds


@pytest.mark.req("SRS-THR-04")
def test_threat_rises_with_every_factor() -> None:
    def threat(position: Vector3, velocity: Vector3, drone: float = 0.9) -> Assessment:
        assessor = Assessor([SITE], ZONES, REGISTER)
        for time in range(40, 50):
            assessor.assess([track(position, time, drone=drone, velocity=velocity)])
        return assess(assessor, track(position, 50, drone=drone, velocity=velocity))

    base = threat(OUTSIDE, (0, -10, 0))
    assert threat(OUTSIDE, (0, -10, 0), drone=0.7).score < base.score
    assert threat((0, 1700, 80), (0, -10, 0)).score < base.score  # outside the warning zone
    assert threat(OUTSIDE, (0, -5, 0)).score < base.score  # slower, so later
    assert threat(OUTSIDE, (10, 0, 0)).score < base.score  # passing by
    assert threat((0, 400, 80), (0, -10, 0)).score > base.score
    assert base.time_to_boundary_s == pytest.approx(70)
    assert base.zone_id == "ring"


@pytest.mark.req("SRS-THR-04")
def test_an_authorised_drone_ranks_far_below_an_intruder() -> None:
    assessor = Assessor([SITE], ZONES, REGISTER)
    intruder = track((300, 2500, 80), number=2)
    for time in (47.0, 48.0, 49.0):
        assessor.receive(status(time), [report(time=time)])
        assessor.assess([track(time=time, velocity=(0, 0, 0)), intruder])
    friend, foe = assessor.assess([track(velocity=(0, 0, 0)), intruder])
    assert friend.authorisation is YES
    assert friend.claimed_id == "SURVEY-1"
    assert friend.score < 0.2 * foe.score


@pytest.mark.req("SRS-THR-04")
@given(
    st.tuples(*[st.floats(-4000, 4000)] * 2, st.floats(0, 500)),
    st.tuples(*[st.floats(-40, 40)] * 3),
    st.floats(0, 1),
)
def test_contributions_add_up_to_the_score(
    position: Vector3, velocity: Vector3, drone: float
) -> None:
    found = assess(
        Assessor([SITE], ZONES, REGISTER), track(position, velocity=velocity, drone=drone)
    )
    assert sum(found.contributions.values()) == pytest.approx(found.score)
    assert 0 <= found.score <= 1
