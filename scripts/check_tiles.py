"""Check the tiles of the full run (scripts/cut_band.py full). Reads every file again; changes nothing.

    python scripts/check_tiles.py           # all 26,166 tiles; exit 1 if anything is wrong
    python scripts/check_tiles.py 10 42     # only these rows

The limits were set before the full cut.
"""
from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from band_tiles import ROWS, STRIDE, STRIP_ROWS, tile_center, tiles_in_row
from cut_band import FULL, OUT as STRIPS, PROCESSES, tile_name
from latitude import TILE, map_to_tile
from strip_test import join_is_exact

MAX_SHIFT_PX = 0.5  # how far the shared half of two neighbors may be off
MAX_GRAY_OFF = 1    # a tile across 180 against the same tile cut from a turned map


@dataclass
class RowResult:
    row: int
    broken: list[str] = field(default_factory=list)
    blank: list[str] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)                    # tile: sha256 of its pixels
    spread: list[tuple[float, str]] = field(default_factory=list)           # low = little to see
    shifts: list[tuple[float, bool, str]] = field(default_factory=list)     # (px, at the join, tiles)
    strips_same: int = 0
    strips_differ: list[str] = field(default_factory=list)
    join: tuple[int, int] = (0, 0)


def read_tile(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        image.load()
        if (image.format, image.size, image.mode) != ("PNG", (TILE, TILE), "L"):
            raise ValueError(f"unexpected image: {image.format} {image.size} {image.mode}")
        return np.asarray(image)


def neighbor_shift(left: np.ndarray, right: np.ndarray, row: int) -> float:
    """How far, in px, the right tile's picture is from where it should be, using the half both tiles show."""
    # The right tile's center, seen in the left tile, gives the true distance between them: just under 320 px.
    lon, lat = tile_center(row, 1)
    step = map_to_tile(lon, lat, *tile_center(row, 0))[0] - TILE / 2
    a, b = (np.ascontiguousarray(half) for half in (left[:, STRIDE:], right[:, :TILE - STRIDE]))
    expected = np.array([STRIDE - step, 0])
    move = np.eye(2, 3, dtype=np.float32)
    stop = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 100, 1e-5)
    try:
        _, move = cv2.findTransformECC(a, b, move, cv2.MOTION_TRANSLATION, stop, None, 5)
    except cv2.error:  # the two halves look nothing alike
        return float("inf")
    return float(np.hypot(*(move[:, 2] - expected)))


def check_row(row: int, tiles: Path, strips: Path) -> RowResult:
    result, images, count = RowResult(row), {}, tiles_in_row(row)
    for col in range(count):
        name = tile_name(row, col)
        if not (tiles / name).exists():
            continue  # counted as missing by check()
        try:
            images[col] = image = read_tile(tiles / name)
        except (OSError, SyntaxError, ValueError) as error:
            result.broken.append(f"{name}: {error}")
            continue
        if image.min() == image.max():
            result.blank.append(name)
        result.hashes[name] = hashlib.sha256(image.tobytes()).hexdigest()
        result.spread.append((float(image.std()), name))
        if row in STRIP_ROWS:
            try:
                same = np.array_equal(image, read_tile(strips / name))
            except (OSError, SyntaxError, ValueError):
                same = False
            if same:
                result.strips_same += 1
            else:
                result.strips_differ.append(name)
    for col, image in images.items():
        right = (col + 1) % count
        if right in images:
            at_join = 0 in (col, right)  # column 0 sits on the 180 line
            result.shifts.append((neighbor_shift(image, images[right], row), at_join, f"r{row:02d} c{col:03d}-c{right:03d}"))
    if len(images) == count:  # else a missing or broken tile is reported already
        result.join = join_is_exact((row,), tiles)
    return result


def check(rows: list[int], tiles: Path = FULL, strips: Path = STRIPS, processes: int = PROCESSES) -> int:
    """Returns the number of checks that failed."""
    expected = {tile_name(row, col) for row in rows for col in range(tiles_in_row(row))}
    allowed = {tile_name(row, col) for row in range(ROWS) for col in range(tiles_in_row(row))}
    present = {path.name for path in tiles.iterdir()} - {".DS_Store"}
    missing, extra = sorted(expected - present), sorted(present - allowed)  # extra: " 2" copies and unfinished files too
    with ProcessPoolExecutor(processes) as pool:
        results = list(pool.map(partial(check_row, tiles=tiles, strips=strips), rows))

    joined = lambda name: [item for r in results for item in getattr(r, name)]
    failed = 0

    def line(ok: bool, text: str, items: list = ()) -> None:
        nonlocal failed
        failed += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {text}" + (f" {list(items)[:10]}" if items else ""))

    by_hash: dict[str, list[str]] = {}
    for r in results:
        for name, digest in r.hashes.items():
            by_hash.setdefault(digest, []).append(name)
    same = [names for names in by_hash.values() if len(names) > 1]
    broken, blank, shifts = joined("broken"), joined("blank"), joined("shifts")
    good = sum(len(r.hashes) for r in results)

    line(not missing, f"tiles there: {len(expected & present)} of {len(expected)}", missing)
    line(not extra, f"extra files, \" 2\" copies or unfinished files: {len(extra)}", extra)
    line(not broken and good == len(expected), f"open and are {TILE} x {TILE} grayscale: {good}, broken {len(broken)}", broken)
    line(not blank, f"blank tiles: {len(blank)}", blank)
    line(not same, f"groups of identical tiles: {len(same)}", same)
    if any(row in STRIP_ROWS for row in rows):
        differ, wanted = joined("strips_differ"), sum(tiles_in_row(r) for r in rows if r in STRIP_ROWS)
        line(sum(r.strips_same for r in results) == wanted, f"equal to the old strip tiles, pixel for pixel: "
             f"{sum(r.strips_same for r in results)} of {wanted}", differ)
    count, worst = sum(r.join[0] for r in results), max(r.join[1] for r in results)
    whole = all(r.join[0] for r in results)
    line(whole and worst <= MAX_GRAY_OFF, f"tiles across 180, cut again from a turned map: {count}, at most {worst} gray levels off")
    for at_join, where in ((True, "beside 180"), (False, "everywhere else")):
        some = [s for s in shifts if s[1] == at_join]
        off = sorted((s for s in some if not s[0] <= MAX_SHIFT_PX), reverse=True)
        text = f"median {np.median([s[0] for s in some]):.3f} px, worst {max(some)[0]:.3f} px" if some else "none to compare"
        line(bool(some) and not off, f"neighbors line up, {where}: {len(some)} pairs, {text}, over {MAX_SHIFT_PX} px: {len(off)}",
             [f"{where_} {px:.2f}" for px, _, where_ in off])
    print("  LOOK  tiles with the least to see:", [f"{name} {spread:.1f}" for spread, name in sorted(joined("spread"))[:6]])
    print("RESULT:", "PASS" if not failed else f"FAIL, {failed} checks")
    return failed


if __name__ == "__main__":
    asked = sys.argv[1:]
    if not all(r.isdecimal() and int(r) < ROWS for r in asked):
        sys.exit(__doc__)
    sys.exit(1 if check(sorted({int(r) for r in asked}) or list(range(ROWS))) else 0)
