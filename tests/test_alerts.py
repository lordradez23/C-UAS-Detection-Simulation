import pytest

from cuas.contracts import Alert, AlertLevel, AlertState, Assessment, Authorisation
from cuas.detect.alerts import AlertManager

GUILTY, FINE = Authorisation.UNAUTHORISED, Authorisation.AUTHORISED


def found(
    time: float,
    authorisation: Authorisation | None = GUILTY,
    score: float = 0.5,
    number: int = 1,
    reason: str = "unidentified",
) -> Assessment:
    return Assessment(
        track_id=number,
        time=time,
        drone_probability=0.9,
        authorisation=authorisation,
        reason=reason,
        claimed_id=None,
        zone_id="ring",
        time_to_boundary_s=40,
        score=score,
        contributions={"presence": score},
    )


def feed(manager: AlertManager, *judgements: Assessment) -> list[Alert]:
    return [alert for j in judgements for alert in manager.update([j], j.time)]


@pytest.mark.req("SRS-THR-05")
def test_a_judgement_must_last_before_it_raises_an_alert() -> None:
    manager = AlertManager()
    assert feed(manager, found(0), found(1, None), found(2)) == []
    (alert,) = feed(manager, found(3))
    assert (alert.alert_id, alert.track_id, alert.raised_at) == (1, 1, 3)
    assert (alert.state, alert.level) == (AlertState.OPEN, AlertLevel.MEDIUM)
    assert alert.reasons[0] == "unidentified"


@pytest.mark.req("SRS-THR-05")
def test_only_notable_changes_are_sent() -> None:
    manager = AlertManager()
    feed(manager, found(0), found(1))
    assert feed(manager, found(2, score=0.55), found(3, score=0.46)) == []
    (rising,) = feed(manager, found(4, score=0.65))
    assert (rising.score, rising.updated_at, rising.raised_at) == (0.65, 4, 1)
    (other,) = feed(manager, found(5, score=0.65, reason="identity mismatch"))
    assert other.reasons[0] == "identity mismatch"


@pytest.mark.req("SRS-THR-05")
def test_levels_do_not_flicker_at_their_limits() -> None:
    manager = AlertManager()
    feed(manager, found(0, score=0.69), found(1, score=0.69))
    scores = (0.71, 0.69, 0.66, 0.70, 0.64)
    changes = feed(manager, *(found(2.0 + i, score=s) for i, s in enumerate(scores)))
    assert [(a.updated_at, a.level) for a in changes] == [
        (2, AlertLevel.HIGH),
        (6, AlertLevel.MEDIUM),
    ]


@pytest.mark.req("SRS-THR-05")
def test_acknowledged_alerts_stay_quiet_until_things_get_worse() -> None:
    manager = AlertManager()
    feed(manager, found(0), found(1))
    assert manager.acknowledge(1, 2.0).state is AlertState.ACKNOWLEDGED
    (same_level,) = feed(manager, found(3, score=0.65))
    assert same_level.state is AlertState.ACKNOWLEDGED
    (worse,) = feed(manager, found(4, score=0.8))
    assert (worse.state, worse.level) == (AlertState.OPEN, AlertLevel.HIGH)


@pytest.mark.req("SRS-THR-05")
def test_a_track_never_has_a_second_alert() -> None:
    manager = AlertManager()
    feed(manager, found(0), found(1))
    assert feed(manager, *(found(t, FINE, reason="approved") for t in range(2, 6))) == []
    (closed,) = feed(manager, found(6, FINE, reason="approved"))
    assert closed.state is AlertState.CLOSED
    assert closed.reasons[0] == "closed: approved"
    assert feed(manager, found(7, FINE), found(8)) == []
    (again,) = feed(manager, found(9))
    assert (again.alert_id, again.raised_at, again.state) == (1, 1, AlertState.OPEN)


@pytest.mark.req("SRS-THR-05")
def test_alerts_close_when_the_track_is_lost() -> None:
    manager = AlertManager()
    feed(manager, found(0), found(1))
    assert manager.update([], 10.0) == []
    (closed,) = manager.update([], 11.0)
    assert closed.reasons[0] == "closed: track lost"
    # A track hidden for a while keeps its alert; one gone for good is forgotten.
    assert manager.known == {1}
    assert [a.alert_id for a in feed(manager, found(20), found(21))] == [1]
    assert manager.update([], 60.0)[0].state is AlertState.CLOSED
    assert manager.known == set()


def test_acknowledging_needs_an_open_alert() -> None:
    manager = AlertManager()
    with pytest.raises(ValueError, match="no current alert 1"):
        manager.acknowledge(1, 0.0)
    feed(manager, found(0), found(1))
    manager.acknowledge(1, 2.0)
    with pytest.raises(ValueError, match="acknowledged"):
        manager.acknowledge(1, 3.0)
