"""Cut a region image into overlapping 640x640 tiles.

Each file is named after the tile's top-left corner in the big image.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

REGION = Path(__file__).resolve().parent.parent / "data" / "regions" / "region_0N_295E.png"
TILE = 640
STRIDE = 320


def offsets(size: int) -> range:
    """Top-left positions along one side, so the last tile ends at the edge."""
    if size < TILE or (size - TILE) % STRIDE:
        raise ValueError(f"size {size} can't be covered exactly by {TILE}px tiles every {STRIDE}px")
    return range(0, size - TILE + 1, STRIDE)


def main() -> None:
    region = Image.open(REGION)
    width, height = region.size
    out_dir = REGION.with_suffix("")  # data/regions/region_0N_295E/
    out_dir.mkdir(exist_ok=True)

    count = 0
    for y in offsets(height):
        for x in offsets(width):
            region.crop((x, y, x + TILE, y + TILE)).save(out_dir / f"x{x:04d}_y{y:04d}.png")
            count += 1
    print(f"saved {count} tiles to {out_dir}")


if __name__ == "__main__":
    main()
