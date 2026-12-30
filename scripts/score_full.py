"""Remove the duplicates of the full run and check it against the limits (docs/full_run_plan.md, part 6).

    python scripts/score_full.py strips                          # must equal strip_test.py's report
    python scripts/score_full.py extract output/aws_step4.dump   # copy the detections; needs Docker
    python scripts/score_full.py owners                          # run the model again on tiles that missed a crater
    python scripts/score_full.py report                          # every limit; exit 1 if a blocking one fails

The limits and rules are imported from strip_test.py, so they exist only once. Only the search is new:
strip_test.py compares every crater with every other, and this looks only at close neighbors.
Boxes that overlap by half (IoU 0.5) have centers at most half a width and half a height apart,
so no match can be missed. The dump is only read.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import strip_test as st
from band_tiles import ROWS, STRIP_ROWS, owner, tile_center, tiles_in_row
from latitude import PX_PER_DEGREE, TILE, tile_to_map
from strip_test import Crater, area, cause, is_join_bug, line_distance, offset

FOUND = ROOT / "output" / "full_run.json"
OWNERS = ROOT / "output" / "full_run_owners.json"
BAND = 0.1  # degrees of latitude searched together


class Near:
    """The overlap (IoU) of one crater with its close neighbors. The formula is strip_test.Pool's."""

    def __init__(self, craters: list[Crater]):
        self.lon, self.lat, self.w, self.h = (np.array([getattr(c, k) for c in craters], float) for k in ("lon", "lat", "w", "h"))
        self.bands = {}
        band = np.floor(self.lat / BAND).astype(int)
        order = np.lexsort((self.lon, band))
        for part in np.split(order, np.flatnonzero(np.diff(band[order])) + 1) if len(craters) else []:
            lon = self.lon[part]  # three times around, so a search can cross 180
            self.bands[int(band[part[0]])] = np.concatenate([lon - 360, lon, lon + 360]), np.tile(part, 3)

    def iou(self, c: Crater) -> tuple[np.ndarray, np.ndarray]:
        """(numbers of the neighbors, lowest first; their overlaps). Everything from IoU 0.5 up is included."""
        squeeze = math.cos(math.radians(c.lat))
        up, side = c.h / 2 / PX_PER_DEGREE + 1e-6, c.w / 2 / PX_PER_DEGREE / squeeze + 1e-6
        near = []
        for band in range(math.floor((c.lat - up) / BAND), math.floor((c.lat + up) / BAND) + 1):
            if band in self.bands:
                lon, numbers = self.bands[band]
                near.append(numbers[lon.searchsorted(c.lon - side):lon.searchsorted(c.lon + side, "right")])
        i = np.sort(np.concatenate(near)) if near else np.empty(0, int)
        dx = ((self.lon[i] - c.lon + 180) % 360 - 180) * PX_PER_DEGREE * squeeze
        dy = (self.lat[i] - c.lat) * PX_PER_DEGREE
        w, h = self.w[i], self.h[i]
        wide = np.minimum(dx + w / 2, c.w / 2) - np.maximum(dx - w / 2, -c.w / 2)
        high = np.minimum(dy + h / 2, c.h / 2) - np.maximum(dy - h / 2, -c.h / 2)
        shared = np.clip(wide, 0, None) * np.clip(high, 0, None)
        return i, shared / (w * h + c.w * c.h - shared)


def match(found: list[Crater], catalog: list[Crater]) -> dict[int, int]:
    near, free, pairs = Near(catalog), np.ones(len(catalog), bool), {}
    for i in sorted(range(len(found)), key=lambda i: -found[i].confidence):
        numbers, overlap = near.iou(found[i])
        overlap = np.where(free[numbers], overlap, 0)
        if len(numbers) and overlap.max() >= st.IOU:
            j = int(numbers[overlap.argmax()])
            pairs[i], free[j] = j, False
    return pairs


def disagreements(raw: list[Crater], rows: tuple[int, ...]) -> tuple[list[list[Crater]], list[list[Crater]]]:
    raw = [c for c in raw if c.whole]
    near, kept = Near(raw), np.array([c.kept for c in raw])
    twice, none = [], []
    for i, c in enumerate(raw):
        numbers, overlap = near.iou(c)
        same = numbers[overlap >= st.IOU]
        others = [j for j in same if raw[j].tile != c.tile]
        case = [c] + [raw[j] for j in others]
        if kept[i]:
            twice += [case for j in others if kept[j] and j > i]
        elif others and not kept[same].any():
            owners = [owner(s.lon, s.lat) for s in case]
            if all(o is not None and o[0] in rows for o in owners):
                none.append(case)
    return twice, none


def real_lost(none: list[list[Crater]], catalog: list[Crater], hit: set[int]) -> set[int]:
    near, lost = Near(catalog), set()
    for sighting in (c for case in none for c in case):
        numbers, overlap = near.iou(sighting)
        if len(numbers) and overlap.max() >= st.IOU and int(numbers[overlap.argmax()]) not in hit:
            lost.add(int(numbers[overlap.argmax()]))
    return lost


def load_found(path: Path) -> tuple[list[Crater], int]:
    """Every detection, of any size. Same numbers as strip_test.load_found, which drops the sizes that don't count."""
    raw, tiles = [], json.loads(path.read_text())
    for name, boxes in tiles.items():
        tile = int(name[1:3]), int(name[5:8])
        center = tile_center(*tile)
        for (x1, y1, x2, y2), confidence in boxes:
            lon, lat = tile_to_map((x1 + x2) / 2, (y1 + y2) / 2, *center)
            whole = min(x1, y1) >= 2 and max(x2, y2) <= TILE - 2
            raw.append(Crater(lon, lat, x2 - x1, y2 - y1, confidence, tile, whole))
    return raw, len(tiles)


def counts(c: Crater) -> bool:
    return st.SMALLEST <= max(c.w, c.h) <= st.LARGEST


def owner_of(case: list[Crater]) -> tuple[int, int]:
    return owner(case[0].lon, case[0].lat)


def look_again(tiles: list[tuple[int, int]], folder: Path) -> dict[tuple[int, int], list[Crater]]:
    """The model on these tiles, down to a low confidence, as in strip_test.owner_detections."""
    from detection import detect
    from worker import weights_path

    seen = {}
    for number, (row, col) in enumerate(tiles, start=1):
        seen[row, col] = []
        for d in detect(str(folder / f"r{row:02d}_c{col:03d}.png"), weights_path(), imgsz=TILE, conf=st.LOW_CONFIDENCE):
            x1, y1, x2, y2 = d.xyxy
            lon, lat = tile_to_map((x1 + x2) / 2, (y1 + y2) / 2, *tile_center(row, col))
            seen[row, col].append(Crater(lon, lat, x2 - x1, y2 - y1, d.confidence, (row, col)))
        if number % 1000 == 0:
            print(f"{number}/{len(tiles)} tiles looked at again", file=sys.stderr, flush=True)
    return seen


def join_is_exact(rows: tuple[int, ...], folder: Path) -> tuple[int, int]:
    """strip_test.join_is_exact, several rows at a time."""
    with ProcessPoolExecutor(6) as pool:
        parts = list(pool.map(st.join_is_exact, [(row,) for row in rows], [folder] * len(rows)))
    return sum(n for n, _ in parts), max(worst for _, worst in parts)


def report(found: Path, rows: tuple[int, ...], folder: Path, pieces: list[int], seen: dict | None = None) -> int:
    from download_trek import check

    everything, tiles = load_found(found)
    raw = [c for c in everything if counts(c)]
    kept = [c for c in raw if c.kept]
    near = st.load_catalog()
    pairs = match(kept, near)
    twice, none = disagreements(raw, rows)
    hit = set(pairs.values())
    if seen is None:
        seen = look_again(sorted({owner_of(case) for case in twice + none}), folder)
    who = [owner(c.lon, c.lat) for c in near]
    labels = np.array([o is not None and o[0] in rows for o in who])
    found_it = np.isin(np.arange(len(near)), list(hit))
    matched = np.isin(np.arange(len(kept)), list(pairs))
    fair = np.array([i not in pairs or labels[pairs[i]] for i in range(len(kept))])
    area_near, area_kept = np.array([area(c) for c in near]), np.array([area(c) for c in kept])
    lon_near, lon_kept = np.array([c.lon for c in near]), np.array([c.lon for c in kept])
    blocking = []

    def line(ok: bool, text: str, blocks: bool = True) -> None:
        print(f"  {'PASS' if ok else 'FAIL' if blocks else 'UNRELIABLE'}  {text}")
        if blocks and not ok:
            blocking.append(text)

    def score(in_near: np.ndarray, in_kept: np.ndarray) -> dict:
        wanted, ours = labels & in_near, fair & in_kept
        recall, precision = (wanted & found_it).sum() / max(wanted.sum(), 1), (ours & matched).sum() / max(ours.sum(), 1)
        return {"catalog": wanted.sum(), "kept": ours.sum(), "recall": recall, "precision": precision,
                "f1": 2 * recall * precision / max(recall + precision, 1e-9)}

    print("EVERYTHING")
    expected = sum(tiles_in_row(r) for r in rows)
    line(tiles == expected, f"tiles finished: {tiles} of {expected}")
    line(check(pieces) == 0, "no missing or broken map pieces")

    for name in ("north", "south"):
        print(f"ORDINARY AREAS, {name.upper()}")
        s = score(area_near == name, area_kept == name)
        mine = [c for c, a in zip(kept, area_kept) if a == name]
        shape = float(np.median([c.w / c.h for c in mine if c.whole]))
        dx, dy = np.median([offset(kept[i], near[j]) for i, j in pairs.items() if area_kept[i] == name], axis=0)
        two, zero = (sum(area(case[0]) == name for case in cases) for cases in (twice, none))
        line(st.SHAPE[0] <= shape <= st.SHAPE[1], f"width / height {shape:.3f}")
        line(two / len(mine) <= st.MAX_TWICE, f"kept twice {two} of {len(mine)} ({two / len(mine):.2%})")
        print(f"        for information: seen by 2+ tiles, kept by none {zero} ({zero / len(mine):.2%})")
        line(max(abs(dx), abs(dy)) <= st.MAX_OFFSET_PX, f"position error {dx:+.2f} px across, {dy:+.2f} px down")
        line(s["recall"] >= st.MIN_FOUND, f"catalog craters found {s['recall']:.1%} of {s['catalog']}")
        line(s["f1"] >= st.MIN_F1, f"F1 {s['f1']:.3f} (precision {s['precision']:.1%})")

    print("CRATERS SEEN BY 2+ TILES, KEPT BY NONE (the whole strips)" if rows == STRIP_ROWS else "CRATERS SEEN BY 2+ TILES, KEPT BY NONE")
    why_none = [cause(case, seen[owner_of(case)]) for case in none]
    bugs = [case for case, why in zip(none, why_none) if why.startswith("BUG")]
    nothing = [case for case, why in zip(none, why_none) if why.startswith("UNEXPLAINED")]
    line(not bugs, f"the owner saw it well, but it was lost: {len(bugs)}")
    print(f"  LOOK  the owner saw nothing there: {len(nothing)}")
    for case in bugs + nothing:
        print("      ", [(c.tile, round(c.lon, 4), round(c.lat, 4), round(max(c.w, c.h) / 10, 1), round(c.confidence, 2)) for c in case])
    lost = np.isin(np.arange(len(near)), list(real_lost(none, near, hit)))
    lat_near = np.array([c.lat for c in near])
    for name, side in (("north", 1), ("south", -1)):
        wanted = labels & (lat_near * side > 0)
        gone = (wanted & lost).sum()
        line(gone / wanted.sum() <= st.MAX_REAL_LOST, f"{name}: real catalog craters lost this way {gone} of {wanted.sum()} ({gone / wanted.sum():.2%})")

    print("THE JOIN AT 180")
    count, worst = join_is_exact(rows, folder)
    line(worst <= 1, f"{count} tiles across the join, cut again from a turned map: at most {worst} gray level off")
    cases = [(kind, case) for kind, cs in (("kept twice", twice), ("kept by none", none))
             for case in cs if any(line_distance(c, 180) <= st.LINE_REACH for c in case)]
    whys = [cause(case, seen[owner_of(case)]) for _, case in cases]
    line(not any(map(is_join_bug, whys)), f"join bugs {sum(map(is_join_bug, whys))}; {len(cases)} disagreements, each shown here:")
    for (kind, case), why in zip(cases, whys):
        print(f"    {kind}, {why}:")
        for c in case:
            print(f"      tile r{c.tile[0]:02d}_c{c.tile[1]:03d} puts it at {c.lon:.4f}, {c.lat:.4f}, size {max(c.w, c.h) / 10:.1f} km, "
                  f"confidence {c.confidence:.2f}, owner by its center {owner(c.lon, c.lat)}")

    plain_near, plain_kept = np.isin(area_near, ("north", "south")), np.isin(area_kept, ("north", "south"))
    both = score(plain_near, plain_kept)
    print(f"THE LIGHTING LINES (all ordinary areas: found {both['recall']:.1%})")
    for name in st.LINES:
        s = score(area_near == name, area_kept == name)
        drop = both["recall"] - s["recall"]
        line(drop <= st.MAX_LINE_DROP, f"{name}: found {s['recall']:.1%} of {s['catalog']}, {-100 * drop:+.1f} points; "
             f"kept {s['kept']}, precision {s['precision']:.1%}", blocks=False)

    print("FOR INFORMATION, longitudes the model never trained on")
    trained = [np.ones(len(near), bool), np.ones(len(kept), bool)]
    for name, (west, east) in st.NEVER_TRAINED.items():
        inside = [(west <= lon) & (lon < east) for lon in (lon_near, lon_kept)]
        trained = [t & ~i for t, i in zip(trained, inside)]
        s = score(inside[0] & plain_near, inside[1] & plain_kept)
        print(f"  {name}: found {s['recall']:.1%} of {s['catalog']}, F1 {s['f1']:.3f}")
    s = score(trained[0] & plain_near, trained[1] & plain_kept)
    print(f"  all other longitudes: found {s['recall']:.1%} of {s['catalog']}, F1 {s['f1']:.3f}")
    print("RESULT:", f"FAIL, {len(blocking)} blocking" if blocking else "PASS, nothing blocks the full run")

    if rows != STRIP_ROWS:
        print("HEADLINE TOTAL")
        if blocking:
            print("  waits: a blocking limit failed, see the plan")
        else:
            mine = [c for c in everything if c.kept]
            big = sum(max(c.w, c.h) >= st.SMALLEST for c in mine)
            print(f"  {big} crater detections of 2 km and up; {len(mine) - big} smaller ones, unreliable; {len(everything)} raw")
    return 1 if blocking else 0


def extract(dump: Path) -> None:
    """Copy the detections out of the backup, without a database. Stops if anything is not as M5 showed it."""
    with open(dump, "rb") as file:
        text = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "postgres:17", "pg_restore", "--data-only", "-t", "tiles", "-f", "-"],
                              stdin=file, stdout=subprocess.PIPE, check=True).stdout.decode()
    found, columns, models = {}, None, set()
    for line in text.split("\n"):
        if line.startswith("COPY "):
            columns = [name.strip() for name in line[line.index("(") + 1:line.index(")")].split(",")]
        elif line == "\\.":
            break
        elif columns:
            row = dict(zip(columns, line.split("\t"), strict=True))
            if row["status"] != "done":
                raise SystemExit(f"{row['image_path']} is {row['status']}")
            models.add(row["model_id"])
            found[Path(row["image_path"]).stem] = [(d["xyxy"], d["confidence"]) for d in json.loads(row["result"].replace("\\\\", "\\"))]
    expected = {f"r{row:02d}_c{col:03d}" for row in range(ROWS) for col in range(tiles_in_row(row))}
    if set(found) != expected or len(models) != 1:
        raise SystemExit(f"not the expected tiles, or more than one model: {len(found)} tiles, {models}")
    FOUND.write_text(json.dumps(found))
    print(f"{len(found)} tiles, {sum(map(len, found.values()))} raw detections, model {models.pop()}")


def main() -> int:
    from cut_band import FULL
    from download_trek import BAND_ROWS, STRIP_ROWS as STRIP_PIECES

    command, rows = sys.argv[1:2], tuple(range(ROWS))
    if command == ["strips"]:
        return report(st.FOUND, STRIP_ROWS, st.TILES, STRIP_PIECES)
    if command == ["extract"] and len(sys.argv) == 3:
        extract(Path(sys.argv[2]))
    elif command == ["owners"]:
        twice, none = disagreements([c for c in load_found(FOUND)[0] if counts(c)], rows)
        tiles = sorted({owner_of(case) for case in twice + none})
        print(f"{len(twice)} kept twice, {len(none)} sightings kept by none; {len(tiles)} tiles to look at again", flush=True)
        seen = look_again(tiles, FULL)
        OWNERS.write_text(json.dumps([[tile, [(c.lon, c.lat, c.w, c.h, c.confidence) for c in cs]] for tile, cs in seen.items()]))
        print(f"saved {len(seen)} tiles")
    elif command == ["report"]:
        seen = {tuple(tile): [Crater(*c, tuple(tile)) for c in cs] for tile, cs in json.loads(OWNERS.read_text())}
        return report(FOUND, rows, FULL, BAND_ROWS, seen)
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
