"""Where does the model fail on the validation split? By size, terrain and error type.

Uses output/val_detections.json (scripts/collect_detections.py val) at the cutoff in config.py.
Writes every classified mistake to output/val_errors.json.

    python scripts/analyze_val_errors.py                 # score everything
    python scripts/analyze_val_errors.py --min-size 20   # ignore detections and labels under 20 px

With --min-size the floor is applied to detections and labels before matching, and the
mistakes go to output/val_errors_min<N>.json so the unfiltered file is left alone.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from huggingface_hub import snapshot_download
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import CONFIDENCE_CUTOFF
from detection_types import Detection
from errors import classify_false_positive, classify_miss
from matching import match_detections
from size_floor import passes_size_floor

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
IOU_THRESHOLD = 0.5
SIZE_BINS = [(0, 40), (40, 80), (80, 160), (160, 10_000)]
TERRAINS = ["dark", "middle", "bright"]  # thirds of the tiles, by average brightness


def size_of(box) -> float:
    return max(box[2] - box[0], box[3] - box[1])


def size_name(box) -> str:
    for low, high in SIZE_BINS:
        if low <= size_of(box) < high:
            return f"{low}-{high}px" if high < 10_000 else f"{low}px+"
    return "?"


def margin(p: float, n: int) -> str:
    """Rough 95% margin of error. Ignores that craters in one tile are alike."""
    return f"±{1.96 * math.sqrt(p * (1 - p) / n):.3f}" if n else "n/a"


def tile_terrain(tiles: list[dict]) -> tuple[dict[str, str], dict[str, float]]:
    """Label each tile dark, middle or bright by its average pixel value."""
    data_dir = Path(
        snapshot_download(
            DATASET_REPO, repo_type="dataset", allow_patterns=["images/val/*"], local_files_only=True
        )
    )
    brightness = {}
    for tile in tiles:
        with Image.open(data_dir / "images" / "val" / tile["tile"]) as img:
            brightness[tile["tile"]] = ImageStat.Stat(img.convert("L")).mean[0]
    ranked = sorted(brightness, key=brightness.get)
    third = len(ranked) / 3
    return {name: TERRAINS[min(int(i / third), 2)] for i, name in enumerate(ranked)}, brightness


def main(min_size: float | None = None) -> None:
    saved = json.loads((ROOT / "output" / "val_detections.json").read_text())
    tiles = saved["tiles"]
    terrain, brightness = tile_terrain(tiles)

    mistakes = []  # one entry per false positive or missed crater
    labels = []    # (tile, label size, terrain, found?) for every labeled crater
    detections = []  # (tile, detection size, terrain, correct?) for every kept detection
    for tile in tiles:
        truth = [tuple(b) for b in tile["truth"]]
        all_dets = [(tuple(d["xyxy"]), d["confidence"]) for d in tile["detections"]]
        if min_size is not None:  # the size floor, before any matching
            truth = [b for b in truth if passes_size_floor(b, min_size)]
            all_dets = [(b, c) for b, c in all_dets if passes_size_floor(b, min_size)]
        kept = [Detection(xyxy=box, confidence=c) for box, c in all_dets if c >= CONFIDENCE_CUTOFF]
        below = [box for box, c in all_dets if c < CONFIDENCE_CUTOFF]
        report = match_detections(kept, truth, IOU_THRESHOLD)
        matched = [gt for _, gt in report.hits]
        where = terrain[tile["tile"]]

        for det, gt in report.hits:
            labels.append((tile["tile"], size_name(gt), where, True))
            detections.append((tile["tile"], size_name(det.xyxy), where, True))
        for det in report.false_positives:
            kind = classify_false_positive(det.xyxy, truth, matched)
            detections.append((tile["tile"], size_name(det.xyxy), where, kind))
            mistakes.append({"tile": tile["tile"], "kind": "false_positive", "type": kind,
                             "box": det.xyxy, "confidence": det.confidence})
        for gt in report.misses:
            kind = classify_miss(gt, [d.xyxy for d in kept], below)
            labels.append((tile["tile"], size_name(gt), where, kind))
            mistakes.append({"tile": tile["tile"], "kind": "miss", "type": kind, "box": gt})

    out = ROOT / "output" / ("val_errors.json" if min_size is None else f"val_errors_min{min_size:g}.json")
    out.write_text(json.dumps(mistakes))

    floor = "no size floor" if min_size is None else f"size floor {min_size:g} px"
    print(f"val, cutoff {CONFIDENCE_CUTOFF}, {floor}: {len(tiles)} tiles, {len(labels)} labeled craters, "
          f"{len(detections)} detections\n")

    def report_table(title, rows, group_index, order, noun):
        print(title)
        for name in order:
            group = [r for r in rows if r[group_index] == name]
            hits = sum(r[3] is True for r in group)
            kinds = Counter(r[3] for r in group if r[3] is not True)
            share = hits / len(group) if group else 0
            print(f"  {name:>9}: {len(group):6d} {noun}, {share:.3f} {margin(share, len(group))}"
                  f"   mistakes: {dict(kinds)}")
        print()

    names = [size_name((0, 0, low, 0)) for low, _ in SIZE_BINS]
    report_table("RECALL by labeled crater size (share of labeled craters found)", labels, 1, names, "labeled")
    report_table("PRECISION by detection size (share of detections that are right)", detections, 1, names, "detected")
    report_table("RECALL by terrain (tile brightness)", labels, 2, TERRAINS, "labeled")
    report_table("PRECISION by terrain (tile brightness)", detections, 2, TERRAINS, "detected")

    print("DETECTIONS per labeled crater by terrain (1.00 means the counts match)")
    for name in TERRAINS:
        found = sum(1 for r in detections if r[2] == name)
        truth_n = sum(1 for r in labels if r[2] == name)
        print(f"  {name:>9}: {found / truth_n:.2f}")
    print()

    totals = Counter((m["kind"], m["type"]) for m in mistakes)
    print("ALL MISTAKES BY TYPE")
    for (kind, type_), count in sorted(totals.items(), key=lambda x: -x[1]):
        print(f"  {kind:>14} / {type_:<15} {count:6d}")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--min-size", type=float, default=None, metavar="PX",
                        help="ignore detections and labels whose longer side is under PX pixels")
    main(parser.parse_args().min_size)
