from pathlib import Path

import numpy as np
import pytest

from cuas.contracts import ObjectClass, SensorSite, Signature, Track, TrackStatus
from cuas.detect.classifier import Classifier, Evidence, Pooling, log_evidence, pool
from cuas.detect.cueing import DwellPlanner
from cuas.evaluate.identity import identify
from cuas.population import random_traffic
from cuas.runner import EVENTS_FILE, SIGNATURES_FILE, run
from cuas.scenario import Platform, Radar, Scenario
from cuas.sim.shapes import random_shape
from cuas.sim.signal import signature_power, synthesise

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


def dwell(platform: Platform, seed: int, distance: float = 400.0) -> Signature:
    rng = np.random.default_rng(seed)
    iq = synthesise(
        RADAR,
        platform,
        0.01,
        np.array([0.0, distance, 60]),
        np.array([4.0, -12.0, 0]),
        RADAR.track_dwell_s,
        rng,
        shape=random_shape(platform, rng),
    )
    velocity, power = signature_power(RADAR, iq, -12.0)
    return Signature("radar-1", 1, 0.0, 0.1, velocity, power)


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


@pytest.mark.req("SRS-CLS-02")
def test_certainty_grows_with_repeated_dwells() -> None:
    classifier = Classifier(Evidence.SIGNATURE)
    now = track(0.0, (0, 400, 60, 4, -12, 0))
    assert classifier.classify([now])[0].class_probabilities[UNKNOWN] == 1
    chances = []
    for seed in range(5):
        classifier.observe(dwell(Platform.MULTIROTOR, seed))
        (judged,) = classifier.classify([now])
        chances.append(judged.class_probabilities[DRONE])
    assert chances[-1] > chances[0]
    assert chances[-1] > 0.9


def test_no_evidence_leaves_tracks_alone() -> None:
    classifier = Classifier(Evidence.NONE)
    tracks = [track(0.0, (0, 400, 60, 4, -12, 0))]
    assert classifier.classify(tracks) == tracks
    assert not classifier.wants_signatures


def test_old_tracks_are_forgotten() -> None:
    classifier = Classifier(Evidence.MOTION)
    classifier.classify([track(0.0, (0, 400, 60, 4, -12, 0), track_id=1)])
    classifier.classify([track(40.0, (0, 400, 60, 4, -12, 0), track_id=2)])
    assert set(classifier._memory) == {2}


@pytest.mark.req("SRS-TRK-08")
def test_dwells_are_shared_out(reference: Scenario) -> None:
    s = reference.sensors[0]
    planner = DwellPlanner(
        [
            SensorSite(
                sensor_id=s.id,
                sensor_kind=s.kind,
                position=s.position,
                coverage_m=s.coverage_m,
                period_s=s.period_s,
            )
        ],
        reference.site.zones,
    )

    def favourite(time: float) -> int:
        near = track(time, (0, 900, 60, 0, -15, 0), 1)
        far = track(time, (0, 2000, 60, 0, -15, 0), 2)
        return max(planner.requests([near, far]), key=lambda r: r.priority).track_id

    assert favourite(0) == 1
    planner.done(1, 0)
    assert favourite(1) == 2
    planner.done(2, 1)
    assert favourite(8) == 1


@pytest.mark.req("SRS-CLS-01", "SRS-CLS-04")
def test_random_traffic_is_classified_and_recorded(tmp_path: Path, reference: Scenario) -> None:
    """A seed far from any used in training. Most birds and drones should be named rightly."""
    scenario = random_traffic(reference, seed=77, duration_s=40.0)
    assert scenario == random_traffic(reference, seed=77, duration_s=40.0)
    assert Scenario.model_validate(scenario.model_dump()) == scenario
    run(scenario, tmp_path, keep_signatures=True)
    found = [s for s in identify(tmp_path / EVENTS_FILE) if (s.confirmed_s or 0) >= 10]
    right = [
        max(s.track.class_probabilities, key=lambda c: s.track.class_probabilities[c])
        == s.object_class
        for s in found
    ]
    assert len(right) > 50
    assert np.mean(right) > 0.6
    saved = np.load(tmp_path / SIGNATURES_FILE)
    text = (tmp_path / EVENTS_FILE).read_text(encoding="utf-8")
    assert len(saved) == text.count('"type":"signature"') > 50
