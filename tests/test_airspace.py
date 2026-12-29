import math

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from cuas.airspace import ApprovedFlight, Circle, Polygon, Zone, ZoneKind, approach, zone_at

L_SHAPE = Polygon(
    shape="polygon", vertices=((0, 0), (200, 0), (200, 100), (100, 100), (100, 200), (0, 200))
)
coordinate = st.floats(-500, 500)


def circle(name: str, kind: ZoneKind, radius: float, **more: float) -> Zone:
    return Zone(id=name, kind=kind, area=Circle(shape="circle", radius_m=radius), **more)


SITE = [
    circle("outer", ZoneKind.SURVEILLANCE, 3000),
    circle("inner", ZoneKind.CRITICAL, 500, ceiling_m=300),
    circle("middle", ZoneKind.WARNING, 1500),
]


@pytest.mark.parametrize(
    ("point", "move"),
    [
        ((50, 150), (0, 0)),
        ((150, 150), (0, -50)),  # in the notch, below and left edges equally near
        ((300, 50), (-100, 0)),
        ((-30, -40), (30, 40)),
    ],
)
def test_shortest_move_into_a_polygon(
    point: tuple[float, float], move: tuple[float, float]
) -> None:
    assert math.hypot(*L_SHAPE.offset(*point)) == pytest.approx(math.hypot(*move))


@given(coordinate, coordinate)
def test_the_move_reaches_the_edge_and_no_nearer_corner_exists(x: float, y: float) -> None:
    for area in (L_SHAPE, Circle(shape="circle", centre=(30, -20), radius_m=120)):
        dx, dy = area.offset(x, y)
        assert math.hypot(*area.offset(x + dx, y + dy)) < 1e-6
        if isinstance(area, Polygon):
            nearest = min(math.dist((x, y), corner) for corner in area.vertices)
            assert math.hypot(dx, dy) <= nearest + 1e-9


def test_impossible_shapes_are_rejected() -> None:
    with pytest.raises(ValidationError, match="cross"):
        Polygon(shape="polygon", vertices=((0, 0), (100, 100), (100, 0), (0, 100)))
    with pytest.raises(ValidationError, match="differ"):
        Polygon(shape="polygon", vertices=((0, 0), (0, 0), (100, 0)))
    with pytest.raises(ValidationError, match="ceiling_m"):
        circle("z", ZoneKind.CRITICAL, 10, floor_m=50, ceiling_m=50)


@pytest.mark.req("SRS-THR-04")
def test_the_most_severe_zone_counts_and_height_matters() -> None:
    for position, expected in (
        ((0, 400, 100), "inner"),
        ((0, 400, 350), "middle"),
        ((0, 2000, 100), "outer"),
        ((0, 3500, 100), None),
    ):
        zone = zone_at(SITE, position)
        assert (zone.id if zone else None) == expected


@pytest.mark.req("SRS-THR-04")
def test_time_to_the_critical_boundary() -> None:
    inbound = approach(SITE, (0, 1500, 100, 0, -20, 0))
    assert (inbound.distance_m, inbound.closing_mps) == pytest.approx((1000, 20))
    assert inbound.time_s == pytest.approx(50)
    assert approach(SITE, (0, 1500, 100, 20, 5, 0)).time_s is None
    assert approach(SITE, (0, 100, 100, 20, 5, 0)).time_s == 0
    # A site without a critical zone protects the most severe kind it has.
    assert approach([SITE[0], SITE[2]], (0, 1500.5, 100, 0, -1, 0)).distance_m == pytest.approx(0.5)


@pytest.mark.req("SRS-THR-01")
def test_an_approval_has_a_place_and_a_time() -> None:
    flight = ApprovedFlight(id="SURVEY-1", area=L_SHAPE, ceiling_m=120, start_s=10, end_s=60)
    assert flight.covers((50, 50, 100), 10)
    assert not flight.covers((50, 50, 100), 60)
    assert not flight.covers((50, 50, 130), 30)
    assert not flight.covers((150, 150, 100), 30)
    with pytest.raises(ValidationError, match="end_s"):
        ApprovedFlight(id="X", area=L_SHAPE, start_s=10, end_s=10)
