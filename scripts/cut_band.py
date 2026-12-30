"""Cut 640 x 640 tiles at 100 m/px from the downloaded Trek pieces, corrected for latitude.

    python scripts/cut_band.py strips          # the three rows near 45 degrees, into ~/moon-data/band_tiles/
    python scripts/cut_band.py full            # all 85 rows, into ~/moon-data/full_tiles/; run again to resume
    python scripts/cut_band.py full 10 42      # only these rows, into the same folder

A full-run tile is written under a temporary name and then renamed, so a file with its final name
is always complete. scripts/check_tiles.py checks the result.
"""
from __future__ import annotations

import fcntl
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from band_tiles import ROWS, STRIP_ROWS, tile_center, tiles_in_row
from latitude import PX_PER_DEGREE, TILE, source_width
from map_data import MAP_DATA

TREK_SIDE = 256
TREK_COLS = 512
TREK_WIDTH = TREK_COLS * TREK_SIDE
TREK_PER_DEGREE = TREK_WIDTH / 360
SCALE = TREK_PER_DEGREE / PX_PER_DEGREE  # Trek pixels per 100 m pixel, about 1.2007
MARGIN = 8                               # extra pixels around the piece, for the resize filter
OUT = MAP_DATA / "band_tiles"
FULL = MAP_DATA / "full_tiles"           # apart from the strips, so the two can be compared
PROCESSES = 6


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


def tile_name(row: int, col: int) -> str:
    return f"r{row:02d}_c{col:03d}.png"


def save_whole(image: Image.Image, final: Path) -> None:
    """The final name appears only once the whole file is written."""
    partial = final.with_name(f".{final.name}.part")
    try:
        image.save(partial, format="PNG")
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)


def cut_row(row: int, out: Path, parent: int | None = None) -> int:
    """Cut the tiles of one row that are not there yet. Returns how many."""
    todo = [col for col in range(tiles_in_row(row)) if not (out / tile_name(row, col)).exists()]
    if not todo:
        return 0
    strip, top_row = load_row(row)
    for col in todo:
        if parent is not None and os.getppid() != parent:
            raise SystemExit("the main program is gone")  # do not keep cutting in the background
        save_whole(cut(strip, top_row, *tile_center(row, col)), out / tile_name(row, col))
    return len(todo)


def cut_full(rows: list[int], out: Path = FULL, processes: int = PROCESSES) -> int:
    """Cut these rows, several at a time. Safe to stop and to run again. Returns how many tiles were cut."""
    out.mkdir(parents=True, exist_ok=True)
    with open(out.with_name(out.name + ".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("another cut is running into the same folder") from None
        for leftover in out.glob(".*.part"):  # from a run that was killed
            leftover.unlink()
        started, made = time.monotonic(), 0
        with ProcessPoolExecutor(processes) as pool:
            jobs = {pool.submit(cut_row, row, out, os.getpid()): row for row in rows}
            try:
                for number, job in enumerate(as_completed(jobs), start=1):
                    made += job.result()
                    print(f"{number}/{len(rows)} rows, row {jobs[job]}: {job.result()} new tiles, "
                          f"{time.monotonic() - started:.0f} s", flush=True)
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)  # do not start the other rows
                raise
    total = sum(tiles_in_row(row) for row in rows)
    print(f"cut {made} tiles, {total - made} were already there, in {out}")
    return made


def main(rows: tuple[int, ...]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    total = 0
    for row in rows:
        strip, top_row = load_row(row)
        for col in range(tiles_in_row(row)):
            cut(strip, top_row, *tile_center(row, col)).save(OUT / tile_name(row, col))
        total += tiles_in_row(row)
        print(f"row {row}: {tiles_in_row(row)} tiles", flush=True)
    print(f"saved {total} tiles to {OUT}")


if __name__ == "__main__":
    command = sys.argv[1:]
    if command == ["strips"]:
        main(STRIP_ROWS)
    elif command[:1] == ["full"] and all(r.isdecimal() and int(r) < ROWS for r in command[1:]):
        cut_full(sorted({int(r) for r in command[1:]}) or list(range(ROWS)))
    else:
        sys.exit(__doc__)
