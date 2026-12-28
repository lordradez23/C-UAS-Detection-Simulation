import math
from typing import Any

import numpy as np
import pytest

from cuas.contracts import ObjectClass
from cuas.scenario import Platform, Scenario, Target
from cuas.sim.motion import truth_at
from cuas.sim.radar import IdealRadar


def target(**changes: Any) -> Target:
    fields: dict[str, Any] = {
        "id": "t",
        "platform": Platform.MULTIROTOR,
        "speed_mps": 10,
        "waypoints": ((0, 0, 100), (0, 100, 100), (50, 100, 100)),
        "start_s": 5,
    }
    return Target(**(fields | changes))


@pytest.mark.req("SRS-SCN-03")
@pytest.mark.parametrize(
    ("time", "state"),
    [
        (5, (0, 0, 100, 0, 10, 0)),
        (10, (0, 50, 100, 0, 10, 0)),
        (15, (0, 100, 100, 10, 0, 0)),
        (17, (20, 100, 100, 10, 0, 0)),
        (60, (50, 100, 100, 0, 0, 0)),
    ],
)
def test_target_follows_waypoints(time: float, state: tuple[float, ...]) -> None:
    truth = truth_at(target(), time)
    assert truth is not None
    assert truth.state == pytest.approx(state)
    assert truth.object_class is ObjectClass.DRONE


def test_target_is_absent_before_it_starts() -> None:
    assert truth_at(target(), 4.9) is None


def test_platform_that_cannot_hover_leaves_at_the_end() -> None:
    plane = target(platform=Platform.FIXED_WING, speed_mps=15)
    assert truth_at(plane, 14.9) is not None
    assert truth_at(plane, 60) is None


def test_ideal_radar_noise_is_unbiased_and_matches_its_stated_accuracy(reference: Scenario) -> None:
    hover = target(waypoints=((600, 800, 10),), speed_mps=0, start_s=0)
    radar = IdealRadar(reference.model_copy(update={"targets": (hover,)}), reference.sensors[0])
    n = 4000
    plots = [radar.scan(0.0, 0.0)[0] for _ in range(n)]
    sigma = np.sqrt(np.diag(plots[0].covariance))
    assert sigma == pytest.approx([2, math.radians(0.3), math.radians(0.5), 0.5])
    truth = [1000, math.atan2(600, 800), 0, 0]
    normalised = (np.array([p.measurement for p in plots]) - truth) / sigma
    assert np.all(np.abs(normalised.mean(axis=0)) < 4 / math.sqrt(n))
    assert np.all(np.abs(normalised.std(axis=0) - 1) < 4 / math.sqrt(2 * n))


def test_ideal_radar_sees_only_within_coverage(reference: Scenario) -> None:
    far = target(id="far", waypoints=((0, 6000, 10),), speed_mps=0, start_s=0)
    near = target(id="near", waypoints=((0, 1000, 10),), speed_mps=0, start_s=0)
    radar = IdealRadar(reference.model_copy(update={"targets": (far, near)}), reference.sensors[0])
    (plot,) = radar.scan(0.0, 0.0)
    assert plot.measurement[0] == pytest.approx(1000, abs=20)


@pytest.mark.req("SRS-EXP-02")
def test_adding_a_target_leaves_other_measurements_unchanged(reference: Scenario) -> None:
    extra = target(id="extra", waypoints=((3000, 0, 50),), speed_mps=0, start_s=0)
    more = reference.model_copy(update={"targets": (extra, *reference.targets)})
    alone, together = (IdealRadar(s, reference.sensors[0]) for s in (reference, more))
    for time in range(5, 10):
        assert alone.scan(time, time)[0] in together.scan(time, time)


@pytest.mark.req("SRS-NFR-02")
def test_plot_order_does_not_reveal_target_order(reference: Scenario) -> None:
    a = target(id="a", waypoints=((0, 1000, 10),), speed_mps=0, start_s=0)
    b = target(id="b", waypoints=((0, 2000, 10),), speed_mps=0, start_s=0)
    scans = [
        IdealRadar(reference.model_copy(update={"targets": t}), reference.sensors[0]).scan(0, 0)
        for t in ((a, b), (b, a))
    ]
    assert scans[0] == scans[1]
