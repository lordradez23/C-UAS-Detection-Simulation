import numpy as np
import pytest

from cuas.contracts import ObjectClass, Track, TrackStatus
from cuas.detect.classifier import Classifier, Evidence, Pooling, log_evidence, pool
from cuas.scenario import Radar

RADAR = Radar()
DRONE, BIRD, UNKNOWN = ObjectClass.DRONE, ObjectClass.BIRD, ObjectClass.UNKNOWN
VELOCITY = np.linspace(-78, 80, 128)


def track(time: float, state: tuple[float, ...], track_id: int = 1) -> Track:
    x, y, z, vx, vy, vz = state
    return Track(
        track_id=track_id,
        time=time,
        status=TrackStatus.CONFIRMED,
        state=(x, y, z, vx, vy, vz),
        covariance=tuple(tuple(row) for row in np.eye(6).tolist()),
        class_probabilities={c: float(c is UNKNOWN) for c in ObjectClass},
        sensor_ids=("radar-1",),
    )


@pytest.mark.req("SRS-CLS-01")
def test_pooling_follows_bayes_rule() -> None:
    motion, dwell_opinion = np.array([0.6, 0.3, 0.1]), np.array([0.5, 0.4, 0.1])
    result = pool(motion, log_evidence(dwell_opinion), 1, Pooling(1.0, 1.0, 0.5))
    # Priors 0.3 each and 0.1 unknown; each opinion counts as three times its probability.
    expected = np.append(0.3 * 3 * motion * 3 * dwell_opinion, 0.1)
    assert result == pytest.approx(expected / expected.sum())
    nothing = pool(None, np.zeros(3), 0, Pooling(1.0, 1.0, 0.5))
    assert nothing == pytest.approx([0.3, 0.3, 0.3, 0.1])


@pytest.mark.req("SRS-CLS-02")
def test_repeated_opinions_count_less_than_fresh_ones() -> None:
    once = log_evidence(np.array([0.5, 0.4, 0.1]))
    single = pool(None, once, 1, Pooling(1, 1, 0))
    assert pool(None, 10 * once, 10, Pooling(1, 1, 1)) == pytest.approx(single)
    fresh = pool(None, 10 * once, 10, Pooling(1, 1, 0))
    between = pool(None, 10 * once, 10, Pooling(1, 1, 0.5))
    assert single[0] < between[0] < fresh[0]


def test_no_evidence_leaves_tracks_alone() -> None:
    classifier = Classifier(Evidence.NONE)
    tracks = [track(0.0, (0, 400, 60, 4, -12, 0))]
    assert classifier.classify(tracks) == tracks
    assert not classifier.wants_signatures
