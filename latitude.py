"""Latitude correction: cut a wider piece of the map, then squeeze it to a square tile.

Every row of the flat map is equally wide, but real circles around the Moon shrink away
from the equator. So the map stretches craters sideways, more and more towards the poles.

All pixels here are 100 m at the equator, the scale of the training tiles.
"""
from __future__ import annotations

import math

TILE = 640
MOON_RADIUS_M = 1_737_400
M_PER_PX = 100.0
PX_PER_DEGREE = math.pi * MOON_RADIUS_M / 180 / M_PER_PX  # about 303.2


def source_width(latitude: float, tile: int = TILE) -> float:
    """How many map pixels wide to cut, so that the squeezed tile has no sideways stretch.

    latitude: the tile's center in degrees, from -90 (south pole) to 90 (north pole).
    Raises ValueError at or beyond the poles, where no width would be right.
    """
    if abs(latitude) >= 90:
        raise ValueError("latitude must be between -90 and 90")
    return tile / math.cos(math.radians(latitude))


def map_to_tile(lon: float, lat: float, center_lon: float, center_lat: float) -> tuple[float, float]:
    """Where a point on the Moon lands in the tile centered at (center_lon, center_lat)."""
    squeeze = TILE / source_width(center_lat)
    lon_difference = (lon - center_lon + 180) % 360 - 180  # the short way around
    x = TILE / 2 + lon_difference * PX_PER_DEGREE * squeeze
    y = TILE / 2 - (lat - center_lat) * PX_PER_DEGREE
    return x, y


def tile_to_map(x: float, y: float, center_lon: float, center_lat: float) -> tuple[float, float]:
    """The reverse: the longitude (-180 to 180) and latitude of a point in the tile."""
    squeeze = TILE / source_width(center_lat)
    lon = center_lon + (x - TILE / 2) / (PX_PER_DEGREE * squeeze)
    lat = center_lat - (y - TILE / 2) / PX_PER_DEGREE
    return (lon + 180) % 360 - 180, lat
