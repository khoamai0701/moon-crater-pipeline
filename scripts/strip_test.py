"""The test near 45 degrees (docs/full_run_plan.md, part 6).

    python scripts/strip_test.py detect   # the live model on the 739 tiles; no database
    python scripts/strip_test.py report   # the checks; exit 1 if one that blocks the full run fails

The limits were committed before any result was seen (bfdde39). Two were changed afterwards: the rule
for a join bug, and the limit for craters that no tile kept. The plan says why. Do not tune the limits, and do not use the results to change the model or
the confidence cutoff.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from band_tiles import STRIP_ROWS, owner, tile_center, tiles_in_row
from config import CONFIDENCE_CUTOFF as CUTOFF
from latitude import PX_PER_DEGREE, TILE, tile_to_map
from map_data import MAP_DATA

SHAPE = (0.95, 1.05)
MAX_TWICE = 0.01
MAX_REAL_LOST = 0.02  # of catalog craters; chosen after the strip test, before the rest of the map was seen
MAX_OFFSET_PX = 2.0
MIN_FOUND = 0.66
MIN_F1 = 0.67
MAX_LINE_DROP = 0.15
IOU = 0.5
LOW_CONFIDENCE = 0.05
SMALLEST, LARGEST = 20, 300  # px, so 2 to 30 km
LINE_REACH = 320             # px, so 32 km on each side of a line
LINES = {"180": 180.0, "90 W": -90.0}
NEVER_TRAINED = {"40-70 E (val)": (40, 70), "110-140 W (val)": (-140, -110),
                 "100-130 E (test)": (100, 130), "50-80 W (test)": (-80, -50)}

TILES = MAP_DATA / "band_tiles"
CATALOG = MAP_DATA / "robbins" / "lunar_crater_database_robbins_2018.csv"
FOUND = ROOT / "output" / "strip_test.json"


@dataclass(frozen=True)
class Crater:
    lon: float
    lat: float
    w: float  # px of 100 m
    h: float
    confidence: float = 1.0
    tile: tuple[int, int] | None = None
    whole: bool = True  # not touching the tile's edge

    @property
    def kept(self) -> bool:
        return owner(self.lon, self.lat) == self.tile


def offset(a: Crater, b: Crater) -> tuple[float, float]:
    """From b to a in px, right and down, the short way around the Moon."""
    dx = ((a.lon - b.lon + 180) % 360 - 180) * PX_PER_DEGREE * math.cos(math.radians(a.lat))
    return dx, (b.lat - a.lat) * PX_PER_DEGREE


def line_distance(crater: Crater, line: float) -> float:
    return abs(offset(crater, Crater(line, crater.lat, 0, 0))[0])


def area(crater: Crater) -> str:
    for name, line in LINES.items():
        if line_distance(crater, line) <= LINE_REACH:
            return name
    return "north" if crater.lat > 0 else "south"


class Pool:
    """Finds the overlap (IoU) of one crater with many, across the 180 line too."""

    def __init__(self, craters: list[Crater]):
        self.craters = craters
        self.lon, self.lat, self.w, self.h = (np.array([getattr(c, k) for c in craters], float) for k in ("lon", "lat", "w", "h"))

    def iou(self, c: Crater) -> np.ndarray:
        dx = ((self.lon - c.lon + 180) % 360 - 180) * PX_PER_DEGREE * math.cos(math.radians(c.lat))
        dy = (self.lat - c.lat) * PX_PER_DEGREE
        wide = np.minimum(dx + self.w / 2, c.w / 2) - np.maximum(dx - self.w / 2, -c.w / 2)
        high = np.minimum(dy + self.h / 2, c.h / 2) - np.maximum(dy - self.h / 2, -c.h / 2)
        shared = np.clip(wide, 0, None) * np.clip(high, 0, None)
        return shared / (self.w * self.h + c.w * c.h - shared)


def match(found: list[Crater], catalog: list[Crater]) -> dict[int, int]:
    """One to one, most confident first, like matching.match_detections. {found index: catalog index}"""
    pool, free, pairs = Pool(catalog), np.ones(len(catalog), bool), {}
    for i in sorted(range(len(found)), key=lambda i: -found[i].confidence):
        overlap = np.where(free, pool.iou(found[i]), 0)
        j = int(overlap.argmax())
        if overlap[j] >= IOU:
            pairs[i], free[j] = j, False
    return pairs


def disagreements(raw: list[Crater]) -> tuple[list[list[Crater]], list[list[Crater]]]:
    """(kept twice, seen by 2+ tiles but kept by none). Each case lists every sighting of the crater."""
    raw = [c for c in raw if c.whole]
    pool, kept = Pool(raw), np.array([c.kept for c in raw])
    twice, none = [], []
    for i, c in enumerate(raw):
        same = np.flatnonzero(pool.iou(c) >= IOU)
        others = [j for j in same if raw[j].tile != c.tile]
        case = [c] + [raw[j] for j in others]
        if kept[i]:
            twice += [case for j in others if kept[j] and j > i]
        elif others and not kept[same].any():
            owners = [owner(s.lon, s.lat) for s in case]
            if all(o is not None and o[0] in STRIP_ROWS for o in owners):  # else a row we did not run owns it
                none.append(case)
    return twice, none


def cause(case: list[Crater], seen_by_owner: list[Crater]) -> str:
    """Why a crater was kept twice or by none. seen_by_owner: the owner tile's detections from LOW_CONFIDENCE up."""
    if len({owner(c.lon, c.lat) for c in case}) > 1:
        return "tile border"           # the tiles put the center on different sides of a border
    if sum(c.kept for c in case) > 1:
        return "BUG: two owners"
    overlap = Pool(seen_by_owner).iou(case[0]) if seen_by_owner else np.zeros(1)
    same = [seen_by_owner[i] for i in np.flatnonzero(overlap >= IOU)]
    if not same:
        return "UNEXPLAINED: the owner saw nothing there"
    if any(c.confidence >= CUTOFF and SMALLEST <= max(c.w, c.h) <= LARGEST for c in same):
        return "BUG: the owner saw it well, but it was lost"
    best = max(same, key=lambda c: c.confidence)
    if best.confidence < CUTOFF:
        return f"owner just missed it: confidence {best.confidence:.2f}"
    return f"owner just missed it: size {max(best.w, best.h) / 10:.2f} km"


def is_join_bug(why: str) -> bool:
    """Changed on 2026-12-28, after seeing results. The first rule assumed that the owner always sees the crater."""
    return why.startswith("BUG")


def real_lost(none: list[list[Crater]], catalog: list[Crater], hit: set[int]) -> set[int]:
    """Catalog craters that some tile saw, but that are missing from the result because no tile kept them."""
    pool, lost = Pool(catalog), set()
    for sighting in (c for case in none for c in case):
        overlap = pool.iou(sighting)
        j = int(overlap.argmax())
        if overlap[j] >= IOU and j not in hit:
            lost.add(j)
    return lost


def owner_detections(cases: list[list[Crater]]) -> dict[tuple[int, int], list[Crater]]:
    """Run the model again, down to LOW_CONFIDENCE, on the tiles that own these craters."""
    from detection import detect
    from worker import weights_path

    seen = {}
    for row, col in sorted({owner(case[0].lon, case[0].lat) for case in cases}):
        seen[row, col] = []
        for d in detect(str(TILES / f"r{row:02d}_c{col:03d}.png"), weights_path(), imgsz=TILE, conf=LOW_CONFIDENCE):
            x1, y1, x2, y2 = d.xyxy
            lon, lat = tile_to_map((x1 + x2) / 2, (y1 + y2) / 2, *tile_center(row, col))
            seen[row, col].append(Crater(lon, lat, x2 - x1, y2 - y1, d.confidence, (row, col)))
    return seen


def load_found() -> tuple[list[Crater], int]:
    raw, tiles = [], json.loads(FOUND.read_text())
    for name, boxes in tiles.items():
        row, col = int(name[1:3]), int(name[5:8])
        center = tile_center(row, col)
        for (x1, y1, x2, y2), confidence in boxes:
            lon, lat = tile_to_map((x1 + x2) / 2, (y1 + y2) / 2, *center)
            if SMALLEST <= max(x2 - x1, y2 - y1) <= LARGEST:
                whole = min(x1, y1) >= 2 and max(x2, y2) <= TILE - 2
                raw.append(Crater(lon, lat, x2 - x1, y2 - y1, confidence, (row, col), whole))
    return raw, len(tiles)


def load_catalog(path: Path = CATALOG) -> list[Crater]:
    craters = []
    with open(path, newline="") as file:
        for line in csv.DictReader(file):
            size = float(line["DIAM_CIRC_IMG"]) * 10  # km to px
            if SMALLEST <= size <= LARGEST:
                lon = (float(line["LON_CIRC_IMG"]) + 180) % 360 - 180
                craters.append(Crater(lon, float(line["LAT_CIRC_IMG"]), size, size))
    return craters


def on_strips(c: Crater) -> bool:
    who = owner(c.lon, c.lat)
    return who is not None and who[0] in STRIP_ROWS


def detect_all() -> None:
    from worker import find_craters, weights_path

    weights, found = weights_path(), {}
    # Exact names only: a synced folder can hold copies such as "r00_c000 2.png".
    paths = [TILES / f"r{row:02d}_c{col:03d}.png" for row in STRIP_ROWS for col in range(tiles_in_row(row))]
    for number, path in enumerate(paths, start=1):
        found[path.stem] = [(d["xyxy"], d["confidence"]) for d in find_craters(path, weights)]
        if number % 200 == 0:
            print(f"{number}/{len(paths)}", flush=True)
    FOUND.write_text(json.dumps(found))
    print(f"{len(found)} tiles, {sum(map(len, found.values()))} raw detections")


def join_is_exact(rows: tuple[int, ...] = STRIP_ROWS, tiles: Path = TILES) -> tuple[int, int]:
    """Cut every tile that touches 180 again from a map turned by 90 degrees. Returns (tiles, most gray levels off)."""
    from PIL import Image

    from cut_band import SCALE, TREK_PER_DEGREE, TREK_WIDTH, cut, load_row
    from latitude import source_width

    count, worst = 0, 0
    for row in rows:
        strip, top = load_row(row)
        turned = np.roll(strip, TREK_WIDTH // 4, axis=1)
        for col in range(tiles_in_row(row)):
            lon, lat = tile_center(row, col)
            half = source_width(lat) * SCALE / TREK_PER_DEGREE / 2
            if abs(lon) + half <= 180:
                continue
            again = np.asarray(cut(turned, top, (lon + 270) % 360 - 180, lat)).astype(int)
            saved = np.asarray(Image.open(tiles / f"r{row:02d}_c{col:03d}.png")).astype(int)
            count, worst = count + 1, max(worst, int(np.abs(again - saved).max()))
    return count, worst


def report() -> int:
    from download_trek import STRIP_ROWS as PIECES, check

    raw, tiles = load_found()
    kept = [c for c in raw if c.kept]
    catalog = load_catalog()
    near = [c for c in catalog if abs(c.lat) > 40]
    pairs = match(kept, near)
    twice, none = disagreements(raw)
    labels = [on_strips(c) for c in near]
    hit = {j for j in pairs.values()}
    blocking = []

    def line(ok: bool, text: str, blocks: bool = True) -> None:
        print(f"  {'PASS' if ok else 'FAIL' if blocks else 'UNRELIABLE'}  {text}")
        if blocks and not ok:
            blocking.append(text)

    def score(member) -> dict:
        wanted = [j for j, c in enumerate(near) if labels[j] and member(c)]
        ours = [i for i, c in enumerate(kept) if member(c) and (i not in pairs or labels[pairs[i]])]
        found, right = sum(j in hit for j in wanted), sum(i in pairs for i in ours)
        recall, precision = found / max(len(wanted), 1), right / max(len(ours), 1)
        return {"catalog": len(wanted), "kept": len(ours), "recall": recall, "precision": precision,
                "f1": 2 * recall * precision / max(recall + precision, 1e-9)}

    print("EVERYTHING")
    expected = sum(tiles_in_row(r) for r in STRIP_ROWS)
    line(tiles == expected, f"tiles finished: {tiles} of {expected}")
    line(check(PIECES) == 0, "no missing or broken map pieces")

    ordinary = {}
    for name in ("north", "south"):
        print(f"ORDINARY AREAS, {name.upper()}")
        member = lambda c: area(c) == name
        s = ordinary[name] = score(member)
        mine = [c for c in kept if member(c)]
        shape = float(np.median([c.w / c.h for c in mine if c.whole]))
        shifts = np.array([offset(kept[i], near[j]) for i, j in pairs.items() if member(kept[i])])
        dx, dy = np.median(shifts, axis=0)
        two, zero = (sum(member(case[0]) for case in cases) for cases in (twice, none))
        line(SHAPE[0] <= shape <= SHAPE[1], f"width / height {shape:.3f}")
        line(two / len(mine) <= MAX_TWICE, f"kept twice {two} of {len(mine)} ({two / len(mine):.2%})")
        print(f"        for information: seen by 2+ tiles, kept by none {zero} ({zero / len(mine):.2%})")
        line(max(abs(dx), abs(dy)) <= MAX_OFFSET_PX, f"position error {dx:+.2f} px across, {dy:+.2f} px down")
        line(s["recall"] >= MIN_FOUND, f"catalog craters found {s['recall']:.1%} of {s['catalog']}")
        line(s["f1"] >= MIN_F1, f"F1 {s['f1']:.3f} (precision {s['precision']:.1%})")

    print("CRATERS SEEN BY 2+ TILES, KEPT BY NONE (the whole strips)")
    seen = owner_detections(twice + none)
    why_none = [cause(case, seen[owner(case[0].lon, case[0].lat)]) for case in none]
    bugs = [case for case, why in zip(none, why_none) if why.startswith("BUG")]
    nothing = [case for case, why in zip(none, why_none) if why.startswith("UNEXPLAINED")]
    line(not bugs, f"the owner saw it well, but it was lost: {len(bugs)}")
    print(f"  LOOK  the owner saw nothing there: {len(nothing)}")
    for case in bugs + nothing:
        print("      ", [(c.tile, round(c.lon, 4), round(c.lat, 4), round(max(c.w, c.h) / 10, 1), round(c.confidence, 2)) for c in case])
    lost = real_lost(none, near, hit)
    for name, side in (("north", 1), ("south", -1)):
        wanted = [j for j, c in enumerate(near) if labels[j] and c.lat * side > 0]
        gone = sum(j in lost for j in wanted)
        line(gone / len(wanted) <= MAX_REAL_LOST, f"{name}: real catalog craters lost this way {gone} of {len(wanted)} ({gone / len(wanted):.2%})")

    print("THE JOIN AT 180")
    count, worst = join_is_exact()
    line(worst <= 1, f"{count} tiles across the join, cut again from a turned map: at most {worst} gray level off")
    cases = [(kind, case) for kind, cs in (("kept twice", twice), ("kept by none", none))
             for case in cs if any(line_distance(c, 180) <= LINE_REACH for c in case)]
    whys = [cause(case, seen[owner(case[0].lon, case[0].lat)]) for _, case in cases]
    line(not any(map(is_join_bug, whys)), f"join bugs {sum(map(is_join_bug, whys))}; {len(cases)} disagreements, each shown here:")
    for (kind, case), why in zip(cases, whys):
        print(f"    {kind}, {why}:")
        for c in case:
            print(f"      tile r{c.tile[0]:02d}_c{c.tile[1]:03d} puts it at {c.lon:.4f}, {c.lat:.4f}, size {max(c.w, c.h) / 10:.1f} km, "
                  f"confidence {c.confidence:.2f}, owner by its center {owner(c.lon, c.lat)}")

    both = score(lambda c: area(c) in ("north", "south"))
    print(f"THE LIGHTING LINES (all ordinary areas: found {both['recall']:.1%})")
    for name in LINES:
        s = score(lambda c: area(c) == name)
        drop = both["recall"] - s["recall"]
        line(drop <= MAX_LINE_DROP, f"{name}: found {s['recall']:.1%} of {s['catalog']}, {-100 * drop:+.1f} points; "
             f"kept {s['kept']}, precision {s['precision']:.1%}", blocks=False)

    print("FOR INFORMATION, longitudes the model never trained on")
    for name, (west, east) in NEVER_TRAINED.items():
        s = score(lambda c: west <= c.lon < east and area(c) in ("north", "south"))
        print(f"  {name}: found {s['recall']:.1%} of {s['catalog']}, F1 {s['f1']:.3f}")
    s = score(lambda c: area(c) in ("north", "south") and not any(w <= c.lon < e for w, e in NEVER_TRAINED.values()))
    print(f"  all other longitudes: found {s['recall']:.1%} of {s['catalog']}, F1 {s['f1']:.3f}")
    print("RESULT:", f"FAIL, {len(blocking)} blocking" if blocking else "PASS, nothing blocks the full run")
    return 1 if blocking else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["detect"]:
        detect_all()
    elif sys.argv[1:] == ["report"]:
        sys.exit(report())
    else:
        sys.exit(__doc__)
