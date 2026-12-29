import math
from typing import Any

import numpy as np
import pytest

from cuas.contracts import ObjectClass
from cuas.scenario import BirdStyle, Flock, Platform, Scenario, Target
from cuas.sim.world import Flight, World
from cuas.terrain import Terrain


def target(**changes: Any) -> Target:
    fields: dict[str, Any] = {
        "id": "t",
        "platform": Platform.MULTIROTOR,
        "speed_mps": 10,
        "waypoints": ((0, 0, 100), (0, 100, 100), (50, 100, 100)),
        "start_s": 5,
    }
    return Target(**(fields | changes))


def flock(**changes: Any) -> Flock:
    fields: dict[str, Any] = {
        "id": "gulls",
        "count": 8,
        "style": BirdStyle.FLAPPING,
        "centre": (0, 1000, 80),
        "radius_m": 200,
        "speed_mps": 12,
    }
    return Flock(**(fields | changes))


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
    assert Flight(target(), Terrain())(time) == pytest.approx(state)


def test_target_is_absent_before_it_starts() -> None:
    assert Flight(target(), Terrain())(4.9) is None


def test_platform_that_cannot_hover_leaves_at_the_end() -> None:
    plane = target(platform=Platform.FIXED_WING, speed_mps=15)
    assert Flight(plane, Terrain())(14.9) is not None
    assert Flight(plane, Terrain())(60) is None


@pytest.mark.req("SRS-SCN-07")
def test_drone_changes_between_transmitting_and_silent(reference: Scenario) -> None:
    drone = target(start_s=0, emitting=True, emission_switches_s=(10, 20))
    world = World(reference.model_copy(update={"targets": (drone,)}))
    emitting = [world.truth(time)[0].emitting for time in (0, 9.9, 10, 19.9, 20, 100)]
    assert emitting == [True, True, False, False, True, True]


@pytest.mark.req("SRS-SCN-04")
def test_birds_fly_at_the_stated_speed_near_their_flock(reference: Scenario) -> None:
    birds = flock()
    world = World(reference.model_copy(update={"targets": (), "flocks": (birds,)}))
    assert len(world.objects) == birds.count
    for time in range(0, 300, 7):
        for truth in world.truth(time):
            assert truth.object_class is ObjectClass.BIRD
            x, y, z, vx, vy, vz = truth.state
            assert abs(math.hypot(x, y - 1000) - birds.radius_m) < 2 * birds.spread_m
            assert abs(z - 80) < 2 * birds.spread_m
            assert abs(math.sqrt(vx**2 + vy**2 + vz**2) - birds.speed_mps) < 2


@pytest.mark.req("SRS-SCN-04")
def test_bird_velocity_is_the_rate_of_change_of_position(reference: Scenario) -> None:
    world = World(reference.model_copy(update={"flocks": (flock(),)}))
    before, now, after = (np.array([t.state for t in world.truth(s)]) for s in (49.99, 50, 50.01))
    assert (after[:, :3] - before[:, :3]) / 0.02 == pytest.approx(now[:, 3:], abs=1e-3)


@pytest.mark.req("SRS-EXP-02")
def test_growing_a_flock_leaves_its_other_birds_unchanged(reference: Scenario) -> None:
    small, large = (
        World(reference.model_copy(update={"flocks": (flock(count=n),)})).truth(30) for n in (3, 9)
    )
    assert [bird for bird in large if bird in small] == small


def test_only_flapping_birds_flap(reference: Scenario) -> None:
    flocks = (flock(), flock(id="kites", style=BirdStyle.SOARING))
    world = World(reference.model_copy(update={"targets": (), "flocks": flocks}))
    assert {o.id.split("-")[0]: o.flapping for o in world.objects} == {
        "gulls": True,
        "kites": False,
    }
