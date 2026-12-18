"""Decision C: ignore boxes that are too small to score fairly.

The labels come from a catalog that is complete only above about 2 km, which is
about 20 px at 100 m/px. A real crater smaller than that has no label, so a
correct detection of it would be scored as a false positive.
"""
from __future__ import annotations

BBox = tuple[float, float, float, float]

DEFAULT_MIN_PX = 20


def passes_size_floor(box: BBox, min_px: float = DEFAULT_MIN_PX) -> bool:
    """True if the box is big enough to score.

    box:    (x1, y1, x2, y2) in pixels.
    min_px: the smallest allowed size. A box passes when max(width, height) >= min_px,
            so a crater sliced by a tile edge (one side short, the other long) still counts.
    """
    x1, y1, x2, y2 = box
    width = x2 - x1
    height = y2 - y1
    return max(width, height) >= min_px
