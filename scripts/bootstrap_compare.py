"""Is model B really better than model A, or is the gap within the noise? (validation split only)

A paired bootstrap over tiles: draw the 450 tiles at random WITH replacement, score both
sides on that same draw, record the F1 difference, repeat. The middle 95% of the differences
is the noise interval. If it sits entirely above 0, the gain is more than sampling noise.

    # same file, without and with the 20 px floor
    python scripts/bootstrap_compare.py --min-size-b 20

    # two different models (files made by scripts/collect_detections.py val)
    python scripts/bootstrap_compare.py --a output/val_old.json --b output/val_new.json

Each side's cutoff is held fixed in the draws (default: config.CONFIDENCE_CUTOFF).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import CONFIDENCE_CUTOFF
from detection_types import Detection
from matching import match_detections
from size_floor import passes_size_floor

IOU_THRESHOLD = 0.5
DEFAULT_FILE = ROOT / "output" / "val_detections.json"


def load_val(path: Path) -> dict[str, dict]:
    """Read a saved detections file, refusing anything that is not the validation split."""
    saved = json.loads(path.read_text())
    if saved["split"] != "val":
        sys.exit(f"{path} is the {saved['split']} split. Decisions use val only; test stays sealed.")
    return {tile["tile"]: tile for tile in saved["tiles"]}


def tile_counts(tile: dict, cutoff: float, min_size: float | None) -> tuple[int, int, int]:
    """(hits, detections, labels) for one tile, scored exactly like analyze_val_errors.py."""
    truth = [tuple(b) for b in tile["truth"]]
    detections = [Detection(xyxy=tuple(d["xyxy"]), confidence=d["confidence"]) for d in tile["detections"]]
    if min_size is not None:  # the size floor, before any matching
        truth = [b for b in truth if passes_size_floor(b, min_size)]
        detections = [d for d in detections if passes_size_floor(d.xyxy, min_size)]
    kept = [d for d in detections if d.confidence >= cutoff]
    report = match_detections(kept, truth, IOU_THRESHOLD)
    return len(report.hits), len(kept), len(truth)


def f1_from_totals(totals: np.ndarray) -> np.ndarray:
    """F1 from summed counts. Precision = hits/detections and recall = hits/labels,
    so F1 = 2PR/(P+R) simplifies to 2*hits / (detections + labels)."""
    hits, detections, labels = totals[..., 0], totals[..., 1], totals[..., 2]
    return 2 * hits / (detections + labels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--a", type=Path, default=DEFAULT_FILE, help="detections file for side A")
    parser.add_argument("--b", type=Path, default=DEFAULT_FILE, help="detections file for side B")
    parser.add_argument("--min-size-a", type=float, default=None, metavar="PX")
    parser.add_argument("--min-size-b", type=float, default=None, metavar="PX")
    parser.add_argument("--cutoff-a", type=float, default=CONFIDENCE_CUTOFF)
    parser.add_argument("--cutoff-b", type=float, default=CONFIDENCE_CUTOFF)
    parser.add_argument("--resamples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    # Step 1: load both files and make sure they cover the same tiles.
    tiles_a, tiles_b = load_val(args.a), load_val(args.b)
    if tiles_a.keys() != tiles_b.keys():
        sys.exit("The two files do not contain the same tiles, so they cannot be paired.")
    names = sorted(tiles_a)

    # Step 2: score every tile once per side. counts[side][i] = (hits, detections, labels).
    counts_a = np.array([tile_counts(tiles_a[n], args.cutoff_a, args.min_size_a) for n in names])
    counts_b = np.array([tile_counts(tiles_b[n], args.cutoff_b, args.min_size_b) for n in names])

    # Step 3: the real, full-val F1 of each side and their difference.
    f1_a, f1_b = f1_from_totals(counts_a.sum(axis=0)), f1_from_totals(counts_b.sum(axis=0))
    observed = f1_b - f1_a

    # Step 4: the paired draw. One set of tile numbers is used for BOTH sides, which is what
    # makes it "paired": a hard tile is hard for both, so its difficulty cancels in the difference.
    rng = np.random.default_rng(args.seed)
    n_tiles = len(names)
    draws = rng.integers(0, n_tiles, size=(args.resamples, n_tiles))  # tiles with replacement

    # Step 5: re-add the per-tile counts for each draw, then turn them into F1 per draw.
    f1_a_draws = f1_from_totals(counts_a[draws].sum(axis=1))
    f1_b_draws = f1_from_totals(counts_b[draws].sum(axis=1))
    diffs = f1_b_draws - f1_a_draws

    # Step 6: the middle 95% of the differences is the noise interval.
    low, high = np.percentile(diffs, [2.5, 97.5])
    low_a, high_a = np.percentile(f1_a_draws, [2.5, 97.5])
    low_b, high_b = np.percentile(f1_b_draws, [2.5, 97.5])

    print(f"{n_tiles} val tiles, {args.resamples} resamples, seed {args.seed}")
    print(f"  A: {args.a.name}, cutoff {args.cutoff_a:g}, size floor {args.min_size_a or 'none'}"
          f"   F1 {f1_a:.4f}  (95% range {low_a:.4f} to {high_a:.4f})")
    print(f"  B: {args.b.name}, cutoff {args.cutoff_b:g}, size floor {args.min_size_b or 'none'}"
          f"   F1 {f1_b:.4f}  (95% range {low_b:.4f} to {high_b:.4f})")
    print(f"\nF1 difference (B minus A): {observed:+.4f}")
    print(f"  95% interval of the difference: {low:+.4f} to {high:+.4f}")
    print(f"  share of resamples where B beats A: {(diffs > 0).mean():.1%}")
    if low > 0:
        print("  The interval is entirely above 0: B is better by more than tile-sampling noise.")
    elif high < 0:
        print("  The interval is entirely below 0: B is worse by more than tile-sampling noise.")
    else:
        print("  The interval includes 0: the gap is within tile-sampling noise.")
    print("  (This covers which-tiles noise only. Epoch and seed noise are measured separately.)")


if __name__ == "__main__":
    main()
