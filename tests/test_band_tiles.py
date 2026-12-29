import math
import random

import numpy as np
import pytest

from band_tiles import (MAX_LATITUDE, ROW_HEIGHT, ROWS, STRIP_ROWS, owned_center, owner,
                        row_latitude, tile_center, tiles_in_row)
from latitude import TILE, map_to_tile
from merging import to_region_box
from scripts.cut_band import SCALE, TREK_PER_DEGREE, TREK_SIDE, TREK_WIDTH, cut, lines_needed
from scripts.download_trek import STRIP_ROWS as DOWNLOADED


def box_at(x, y):
    return (x - 10, y - 10, x + 10, y + 10)


def claims(lon, lat, tiles):
    """Every tile that sees a crater centered here AND says it owns it."""
    found = []
    for row, col in tiles:
        x, y = map_to_tile(lon, lat, *tile_center(row, col))
        if 0 <= x <= TILE and 0 <= y <= TILE and owned_center(box_at(x, y), row, col):
            found.append((row, col))
    return found


def strip_limits(row):
    """The latitudes a row owns, bottom and top."""
    top = MAX_LATITUDE if row == 0 else row_latitude(row) + ROW_HEIGHT / 2
    bottom = -MAX_LATITUDE if row == ROWS - 1 else row_latitude(row) - ROW_HEIGHT / 2
    return bottom, top


def neighbors(lon, lat):
    """All tiles close enough to see the spot, found without using owner()."""
    for row in range(ROWS):
        if abs(row_latitude(row) - lat) < 1.2 * ROW_HEIGHT:
            count = tiles_in_row(row)
            nearest = round((lon + 180) / 360 * count)
            yield from ((row, (nearest + step) % count) for step in (-2, -1, 0, 1, 2))


def test_every_spot_on_the_strips_has_exactly_one_owner():
    rng = random.Random(0)
    for _ in range(9000):
        row = rng.choice(STRIP_ROWS)
        lon, lat = rng.uniform(-180, 180), rng.uniform(*strip_limits(row))
        found = claims(lon, lat, neighbors(lon, lat))
        assert len(found) == 1 and found[0][0] == row, (lon, lat, found)


def test_spots_exactly_on_borders_have_exactly_one_owner():
    for row in STRIP_ROWS:
        count = tiles_in_row(row)
        bottom, top = strip_limits(row)
        for col in range(count):
            lon = ((col + 0.5) * 360 / count) % 360 - 180  # the border between two columns
            for lat in (row_latitude(row), top, bottom):    # corners too
                assert len(claims(lon, lat, neighbors(lon, lat))) == 1, (lon, lat)


def test_borders_between_all_rows_have_exactly_one_owner():
    for row in range(ROWS - 1):
        lat = row_latitude(row) - ROW_HEIGHT / 2
        for lon in (-180, -90, 0.1, 77.7):
            assert len(claims(lon, lat, neighbors(lon, lat))) == 1, (lon, row)


def test_the_strips_need_only_downloaded_pieces():
    for row in STRIP_ROWS:
        _, first, end = lines_needed(row_latitude(row))
        assert {first // TREK_SIDE, (end - 1) // TREK_SIDE} <= set(DOWNLOADED)


def test_no_far_away_tile_claims_a_spot():
    """The other tests ask nearby tiles only. This one asks every tile on the strips."""
    tiles = [(row, col) for row in STRIP_ROWS for col in range(tiles_in_row(row))]
    for lon, lat in [(180, 44), (-180, 44), (179.999, -44), (-90, 43), (0, 44.9), (123.4, -45)]:
        assert len(claims(lon, lat, tiles)) == 1


@pytest.mark.parametrize("lon", [180, -180, 179.9, -179.9])
def test_the_180_line_belongs_to_column_0(lon):
    assert owner(lon, row_latitude(0)) == (0, 0)


def test_outside_the_band_has_no_owner():
    assert owner(10, 45.01) is None and owner(10, -45.01) is None


def test_same_rule_as_the_square_region():
    """Rows use exactly the 160 to 480 rule of merging.py; columns differ by under 0.7 px."""
    rng = random.Random(1)
    for _ in range(3000):
        x, y = rng.uniform(0, 640), rng.uniform(0, 640)
        if min(abs(x - 160), abs(x - 480)) < 0.7 or min(abs(y - 160), abs(y - 480)) < 1e-6:
            continue
        old = to_region_box(box_at(x, y), 320, 320, 10_000) is not None
        assert (owned_center(box_at(x, y), 1, 7) is not None) == old, (x, y)


def test_grid_size():
    assert [tiles_in_row(r) for r in STRIP_ROWS] == [245, 249, 245]
    assert sum(tiles_in_row(r) for r in range(ROWS)) == 26_166


TOP = int((90 - row_latitude(0)) * TREK_PER_DEGREE - 420)


def crater_map(lon, lat, radius_px=50):
    """A gray strip of map with one dark round crater, stretched sideways as the real map is."""
    y, x = np.ogrid[TOP:TOP + 840, 0:TREK_WIDTH]
    dx = (x + 0.5 - (lon + 180) * TREK_PER_DEGREE + TREK_WIDTH / 2) % TREK_WIDTH - TREK_WIDTH / 2
    dy = y + 0.5 - (90 - lat) * TREK_PER_DEGREE
    inside = (dx * math.cos(math.radians(lat))) ** 2 + dy ** 2 <= (radius_px * SCALE) ** 2
    return np.where(inside, 20, 200).astype(np.uint8)


@pytest.mark.parametrize("lon", [180, -180, 30])
def test_a_crater_is_cut_round_whole_and_in_the_right_place(lon):
    lat = row_latitude(0)
    center = tile_center(*owner(lon, lat))
    dark = np.asarray(cut(crater_map(lon, lat), TOP, *center)) < 110
    columns, rows = np.flatnonzero(dark.any(0)), np.flatnonzero(dark.any(1))
    assert len(columns) == pytest.approx(100, abs=2) and len(rows) == pytest.approx(100, abs=2)
    x, y = map_to_tile(lon, lat, *center)
    assert columns.mean() + 0.5 == pytest.approx(x, abs=1) and rows.mean() + 0.5 == pytest.approx(y, abs=1)


def test_the_join_equals_a_cut_from_a_shifted_map():
    strip = np.random.default_rng(0).integers(0, 255, (840, TREK_WIDTH), np.uint8)
    lat, quarter = row_latitude(0), TREK_WIDTH // 4
    across = np.asarray(cut(strip, TOP, -180, lat))
    assert np.array_equal(across, np.asarray(cut(np.roll(strip, quarter, axis=1), TOP, -90, lat)))


def test_lines_that_are_not_loaded_are_an_error():
    with pytest.raises(ValueError):
        cut(np.zeros((100, TREK_WIDTH), np.uint8), TOP, 0, row_latitude(0))
