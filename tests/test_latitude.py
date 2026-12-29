import math

import pytest

from latitude import MOON_RADIUS_M, map_to_tile, source_width, tile_to_map


@pytest.mark.parametrize("latitude, width", [(0, 640), (45, 905.0967), (60, 1280)])
def test_known_widths(latitude, width):
    assert source_width(latitude) == pytest.approx(width, abs=0.001)


@pytest.mark.parametrize("latitude", [10, 44.32, 45])
def test_north_and_south_are_the_same(latitude):
    assert source_width(-latitude) == pytest.approx(source_width(latitude))


def test_width_follows_the_tile_size():
    assert source_width(60, tile=320) == pytest.approx(640)


@pytest.mark.parametrize("latitude", [90, -90, 91, -120])
def test_poles_and_beyond_are_refused(latitude):
    with pytest.raises(ValueError):
        source_width(latitude)


@pytest.mark.parametrize("latitude", [0, 30, 45, -45])
def test_a_round_crater_stays_round(latitude):
    """A 10 km crater must be 100 px wide and 100 px tall at every latitude."""
    radius_m = 5_000
    up = math.degrees(radius_m / MOON_RADIUS_M)
    side = math.degrees(radius_m / (MOON_RADIUS_M * math.cos(math.radians(latitude))))
    left, _ = map_to_tile(20 - side, latitude, 20, latitude)
    right, _ = map_to_tile(20 + side, latitude, 20, latitude)
    _, top = map_to_tile(20, latitude + up, 20, latitude)
    _, bottom = map_to_tile(20, latitude - up, 20, latitude)
    assert right - left == pytest.approx(100, abs=0.01)
    assert bottom - top == pytest.approx(100, abs=0.01)


@pytest.mark.parametrize("center_lon, center_lat", [(0, 0), (295, 0), (100, 44.32), (-60, -44.32), (179.9, 45)])
@pytest.mark.parametrize("x, y", [(320, 320), (0, 0), (639, 10), (170.5, 480.25)])
def test_there_and_back(x, y, center_lon, center_lat):
    lon, lat = tile_to_map(x, y, center_lon, center_lat)
    assert map_to_tile(lon, lat, center_lon, center_lat) == pytest.approx((x, y), abs=1e-6)
