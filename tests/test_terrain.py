import pytest

from cuas.terrain import Building, Hill, Terrain, is_blocked

BLOCK = Terrain(buildings=(Building(centre=(0, 100), size=(20, 10), height_m=30),))
HILL = Terrain(hills=(Hill(centre=(0, 1000), height_m=100, radius_m=200),))


@pytest.mark.req("SRS-SCN-05")
@pytest.mark.parametrize(
    ("start", "end", "blocked"),
    [
        ((0, 0, 10), (0, 200, 10), True),  # straight through
        ((0, 0, 40), (0, 200, 40), False),  # over the roof
        ((30, 0, 10), (30, 200, 10), False),  # past the side
        ((0, 0, 10), (0, 90, 10), False),  # stops short
        ((0, 0, 0), (0, 200, 65), False),  # 30.9 m high at the near wall
        ((0, 0, 0), (0, 200, 50), True),  # 23.75 m high at the near wall
        ((0, 100, 31), (0, 100, 90), False),  # straight up from the roof
    ],
)
def test_building_blocks_only_lines_through_it(
    start: tuple[float, float, float], end: tuple[float, float, float], blocked: bool
) -> None:
    assert is_blocked(BLOCK, start, end) is blocked
    assert is_blocked(BLOCK, end, start) is blocked


@pytest.mark.req("SRS-SCN-05")
def test_hill_hides_low_targets_only() -> None:
    sensor = (0.0, 0.0, 10.0)
    assert is_blocked(HILL, sensor, (0, 2000, 60))
    # A line grazing the 100 m summit from 10 m reaches 190 m at twice the distance.
    assert is_blocked(HILL, sensor, (0, 2000, 180))
    assert not is_blocked(HILL, sensor, (0, 2000, 200))
    assert not is_blocked(HILL, sensor, (2000, 0, 60))


def test_flat_open_ground_blocks_nothing() -> None:
    assert not is_blocked(Terrain(), (0, 0, 1), (5000, 0, 1))
