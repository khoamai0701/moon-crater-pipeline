"""Combine the craters found in overlapping tiles into one set for the whole region."""
from __future__ import annotations

BBox = tuple[float, float, float, float]

TILE = 640
STRIDE = 320


def to_region_box(box: BBox, x_offset: int, y_offset: int, region_size: int) -> BBox | None:
    """Move a tile's box into region coordinates, if this tile owns it.

    box is (x1, y1, x2, y2) in tile pixels. Returns None when the box's center
    is outside the tile's owned area, so another tile is responsible for it.
    """
    x1, y1, x2, y2 = box
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2

    left = 0 if x_offset == 0 else 160
    right = 640 if x_offset + TILE == region_size else 480
    top = 0 if y_offset == 0 else 160
    bottom = 640 if y_offset + TILE == region_size else 480
    if  left <= cx < right and top <= cy < bottom:
        return (x1 + x_offset, y1 + y_offset, x2 + x_offset, y2 + y_offset)
    return None
