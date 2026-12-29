import numpy as np
import pytest

from cuas.population import DRONES, REACH_M, SPEED, random_traffic
from cuas.scenario import Platform, Scenario, Target


@pytest.fixture
def traffic(reference: Scenario) -> list[Target]:
    return [t for seed in range(150) for t in random_traffic(reference, seed).targets]


def test_same_seed_gives_the_same_traffic(reference: Scenario) -> None:
    first = random_traffic(reference, seed=77)
    assert first == random_traffic(reference, seed=77)
    assert first != random_traffic(reference, seed=78)
    assert Scenario.model_validate(first.model_dump()) == first


@pytest.mark.req("SRS-CLS-04")
def test_place_and_height_do_not_give_the_class_away(traffic: list[Target]) -> None:
    """Drones and birds start equally far out and equally high, within sampling error."""

    def starts(birds: bool) -> np.ndarray[tuple[int, int], np.dtype[np.float64]]:
        chosen = [
            t for t in traffic if (t.platform is Platform.BIRD if birds else t.platform in DRONES)
        ]
        return np.array(
            [(np.hypot(*t.waypoints[0][:2]), t.waypoints[0][2]) for t in chosen], dtype=np.float64
        )

    birds, drones = starts(birds=True), starts(birds=False)
    spread = np.sqrt(birds.var(axis=0) / len(birds) + drones.var(axis=0) / len(drones))
    assert (np.abs(birds.mean(axis=0) - drones.mean(axis=0)) < 4 * spread).all()
    assert birds[:, 0].min() >= REACH_M[0] - 1
    assert drones[:, 0].max() <= REACH_M[1] + 1


def test_speeds_and_sizes_overlap(traffic: list[Target]) -> None:
    for platform in (Platform.MULTIROTOR, Platform.BIRD):
        chosen = [t for t in traffic if t.platform is platform]
        speeds = [t.speed_mps for t in chosen]
        assert min(speeds) >= SPEED[platform][0]
        assert min(speeds) < 7
        assert max(speeds) > 18
        sizes = [t.rcs_m2 for t in chosen if t.rcs_m2 is not None]
        assert min(sizes) < 0.01 < max(sizes)
