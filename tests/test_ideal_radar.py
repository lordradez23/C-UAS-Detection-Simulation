import math
from typing import Any

import numpy as np
import pytest

from cuas.scenario import Platform, Scenario, Target
from cuas.sim.radar import IdealRadar
from cuas.sim.world import World


def target(**changes: Any) -> Target:
    fields: dict[str, Any] = {
        "id": "t",
        "platform": Platform.MULTIROTOR,
        "speed_mps": 10,
        "waypoints": ((0, 0, 100), (0, 100, 100), (50, 100, 100)),
        "start_s": 5,
    }
    return Target(**(fields | changes))


def radar_for(scenario: Scenario, *targets: Target) -> IdealRadar:
    scenario = scenario.model_copy(update={"targets": targets})
    return IdealRadar(scenario, World(scenario), scenario.sensors[0])


def test_ideal_radar_noise_is_unbiased_and_matches_its_stated_accuracy(reference: Scenario) -> None:
    hover = target(waypoints=((600, 800, 10),), speed_mps=0, start_s=0)
    radar = radar_for(reference, hover)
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
    radar = radar_for(reference, far, near)
    (plot,) = radar.scan(0.0, 0.0)
    assert plot.measurement[0] == pytest.approx(1000, abs=20)


@pytest.mark.req("SRS-EXP-02")
def test_adding_a_target_leaves_other_measurements_unchanged(reference: Scenario) -> None:
    extra = target(id="extra", waypoints=((3000, 0, 50),), speed_mps=0, start_s=0)
    alone = radar_for(reference, *reference.targets)
    together = radar_for(reference, extra, *reference.targets)
    for time in range(5, 10):
        assert alone.scan(time, time)[0] in together.scan(time, time)


@pytest.mark.req("SRS-NFR-02")
def test_plot_order_does_not_reveal_target_order(reference: Scenario) -> None:
    a = target(id="a", waypoints=((0, 1000, 10),), speed_mps=0, start_s=0)
    b = target(id="b", waypoints=((0, 2000, 10),), speed_mps=0, start_s=0)
    scans = [radar_for(reference, *targets).scan(0, 0) for targets in ((a, b), (b, a))]
    assert scans[0] == scans[1]
