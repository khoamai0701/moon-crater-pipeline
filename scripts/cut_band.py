"""Cut 640 x 640 tiles at 100 m/px from the downloaded Trek pieces, corrected for latitude.

    python scripts/cut_band.py strips    # the three rows near 45 degrees, into ~/moon-data/band_tiles/
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from band_tiles import STRIP_ROWS, tile_center, tiles_in_row
from latitude import PX_PER_DEGREE, TILE, source_width
from map_data import MAP_DATA

TREK_SIDE = 256
TREK_COLS = 512
TREK_WIDTH = TREK_COLS * TREK_SIDE
TREK_PER_DEGREE = TREK_WIDTH / 360
SCALE = TREK_PER_DEGREE / PX_PER_DEGREE  # Trek pixels per 100 m pixel, about 1.2007
MARGIN = 8                               # extra pixels around the piece, for the resize filter
OUT = MAP_DATA / "band_tiles"


def lines_needed(lat: float) -> tuple[float, int, int]:
    """Where a tile at this latitude starts, and the first and last+1 map lines to read."""
    height = TILE * SCALE
    top = (90 - lat) * TREK_PER_DEGREE - height / 2
    return top, int(np.floor(top)) - MARGIN, int(np.ceil(top + height)) + MARGIN


def cut(strip: np.ndarray, top_row: int, lon: float, lat: float) -> Image.Image:
    """One tile. strip is the full width of the map; its first line is map line top_row."""
    width, height = source_width(lat) * SCALE, TILE * SCALE
    left = (lon + 180) * TREK_PER_DEGREE - width / 2
    x0, x1 = int(np.floor(left)) - MARGIN, int(np.ceil(left + width)) + MARGIN
    top, y0, y1 = lines_needed(lat)
    if y0 < top_row or y1 > top_row + strip.shape[0]:
        raise ValueError(f"map lines {y0} to {y1} are needed, but not all are loaded")
    # The join at 180: a column past either end of the map continues at the other end.
    columns = np.arange(x0, x1) % strip.shape[1]
    piece = Image.fromarray(strip[y0 - top_row:y1 - top_row, columns])
    box = (left - x0, top - y0, left - x0 + width, top - y0 + height)
    return piece.resize((TILE, TILE), Image.Resampling.LANCZOS, box=box)


def load_lines(first: int, last: int) -> tuple[np.ndarray, int]:
    """The full-width map lines that hold first..last, and the number of the first line loaded."""
    from download_trek import OUT as PIECES, check_image

    trek_rows = range(first // TREK_SIDE, last // TREK_SIDE + 1)
    strip = np.empty((len(trek_rows) * TREK_SIDE, TREK_WIDTH), np.uint8)
    for j, row in enumerate(trek_rows):
        for col in range(TREK_COLS):  # a missing piece raises an error; it is never filled with black
            piece = check_image((PIECES / f"{row}/{col}.jpg").read_bytes())
            strip[j * TREK_SIDE:(j + 1) * TREK_SIDE, col * TREK_SIDE:(col + 1) * TREK_SIDE] = piece
    return strip, trek_rows.start * TREK_SIDE


def load_row(row: int) -> tuple[np.ndarray, int]:
    _, first, end = lines_needed(tile_center(row, 0)[1])
    return load_lines(first, end - 1)


def main(rows: tuple[int, ...]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for row in rows:
        strip, top_row = load_row(row)
        for col in range(tiles_in_row(row)):
            cut(strip, top_row, *tile_center(row, col)).save(OUT / f"r{row:02d}_c{col:03d}.png")
        total += tiles_in_row(row)
        print(f"row {row}: {tiles_in_row(row)} tiles", flush=True)
    print(f"saved {total} tiles to {OUT}")


if __name__ == "__main__":
    if sys.argv[1:] != ["strips"]:
        sys.exit(__doc__)
    main(STRIP_ROWS)
