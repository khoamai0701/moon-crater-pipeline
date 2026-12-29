"""The grid of tiles from 45 S to 45 N, and which tile owns which spot.

Rows are 320 px (32 km) apart. Each row goes once around the Moon, with its tiles spread
evenly, a little under 320 px apart. Column 0 is centered on the 180 degree line, where the
flat map's two ends meet, so a crater on that line is well inside one tile's own area.

The ownership rule is the one in merging.py: a tile owns its middle, the left and top edges
count as inside, the right and bottom edges do not. It is written with longitude and
latitude here, because these tiles sit on a circle and not on one square image.
"""
from __future__ import annotations

import math

from latitude import PX_PER_DEGREE, tile_to_map

BBox = tuple[float, float, float, float]

STRIDE = 320
MAX_LATITUDE = 45.0
ROWS = 85
ROW_HEIGHT = STRIDE / PX_PER_DEGREE  # in degrees, about 1.055
STRIP_ROWS = (0, 1, 84)              # the two northernmost rows and the southernmost


def row_latitude(row: int) -> float:
    """The center of a row. Row 0 is the northernmost, row 42 is on the equator."""
    return (ROWS // 2 - row) * ROW_HEIGHT


def tiles_in_row(row: int) -> int:
    around = 360 * PX_PER_DEGREE * math.cos(math.radians(row_latitude(row)))
    return math.ceil(around / STRIDE)


def tile_center(row: int, col: int) -> tuple[float, float]:
    """Longitude (-180 to 180) and latitude of a tile's center."""
    return col * 360 / tiles_in_row(row) % 360 - 180, row_latitude(row)


def owner(lon: float, lat: float) -> tuple[int, int] | None:
    """The one tile (row, column) that owns this spot, or None outside 45 S to 45 N."""
    if abs(lat) > MAX_LATITUDE:
        return None
    # Rounding (to far less than a millimeter) makes two tiles agree about a spot exactly on their border.
    rows_down = round((row_latitude(0) - lat) / ROW_HEIGHT + 0.5, 9)
    row = min(max(math.floor(rows_down), 0), ROWS - 1)
    count = tiles_in_row(row)
    columns_right = round((lon + 180) / (360 / count) + 0.5, 9)
    return row, math.floor(columns_right) % count


def owned_center(box: BBox, row: int, col: int) -> tuple[float, float] | None:
    """Longitude and latitude of a box's center if this tile owns it, otherwise None.

    box is (x1, y1, x2, y2) in the tile's pixels.
    """
    x1, y1, x2, y2 = box
    lon, lat = tile_to_map((x1 + x2) / 2, (y1 + y2) / 2, *tile_center(row, col))
    return (lon, lat) if owner(lon, lat) == (row, col) else None
