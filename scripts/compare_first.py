"""During the full run: do the first 494 tiles match the Mac results? (docs/full_run_plan.md, part 6)

    DATABASE_URL=... python scripts/compare_first.py

Only reads. Exit 0: match. Exit 1: no match, stop the run. Exit 2: not finished yet, try again later.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from band_tiles import tiles_in_row
from config import CONFIDENCE_CUTOFF as CUTOFF
from matching import iou

MAC = ROOT / "output" / "strip_test.json"
NAMES = [f"r{row:02d}_c{col:03d}" for row in (0, 1) for col in range(tiles_in_row(row))]

# Set before the run, from the 450 tiles that the Mac and AWS both did in step 2.
MAX_EDGE = 0.01     # px
MAX_SCORE = 0.0001  # between the two scores, and between a missing crater's score and the cutoff
SAME_CRATER = 0.7   # overlap above which the model treats two boxes as one crater
MAX_SWAPS = 10


def compare(mac: list, aws: list) -> tuple[list[str], list[str], list[str]]:
    """One tile, as (box, score) pairs. Returns (swapped, borderline, wrong), each a list of lines to print."""
    def same_score(a, b):
        return abs(a[1] - b[1]) <= MAX_SCORE

    def same_box(a, b):
        return max(abs(p - q) for p, q in zip(a[0], b[0])) <= MAX_EDGE

    left, unmatched, swapped, borderline, wrong = list(aws), [], [], [], []
    for a in mac:
        b = next((b for b in left if same_box(a, b) and same_score(a, b)), None)
        if b:
            left.remove(b)
        else:
            unmatched.append(a)
    for a in unmatched:
        b = next((b for b in left if iou(a[0], b[0]) > SAME_CRATER and same_score(a, b)), None)
        if b:
            left.remove(b)
            swapped.append(f"Mac {a}, AWS {b}")
        else:
            (borderline if a[1] - CUTOFF <= MAX_SCORE else wrong).append(f"only on the Mac: {a}")
    for b in left:
        (borderline if b[1] - CUTOFF <= MAX_SCORE else wrong).append(f"only on AWS: {b}")
    return swapped, borderline, wrong


def main() -> int:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("set DATABASE_URL first: this script has no default database")
    mac = json.loads(MAC.read_text())
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT image_path, status, result FROM tiles WHERE image_path = ANY(%s)",
                            [[f"full_tiles/{name}.png" for name in NAMES]]).fetchall()
    tiles = {Path(path).stem: (status, result) for path, status, result in rows}
    if any(status in ("pending", "processing") for status, _ in tiles.values()):
        print("not finished yet:", sum(status == "done" for status, _ in tiles.values()), "of", len(NAMES), "done")
        return 2

    totals = {"swapped": 0, "borderline": 0, "WRONG": 0}
    for name in NAMES:
        status, result = tiles.get(name, ("not in the queue", None))
        if status == "done":
            lists = compare(mac[name], [(c["xyxy"], c["confidence"]) for c in result])
        else:
            lists = [], [], [f"the tile is {status}"]
        for kind, lines in zip(totals, lists):
            totals[kind] += len(lines)
            for line in lines:
                print(f"{kind:10}  {name}  {line}")
    good = totals["WRONG"] == 0 and totals["swapped"] <= MAX_SWAPS
    print(f"{len(NAMES)} tiles, {sum(len(mac[n]) for n in NAMES)} Mac detections; {totals}, at most {MAX_SWAPS} swapped allowed")
    print("MATCH: let the run continue" if good else "NO MATCH: STOP THE RUN")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
