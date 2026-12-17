"""Precision, recall and F1 at each confidence cutoff, from saved detections.

Usage: python scripts/threshold_curve.py val
Run scripts/collect_detections.py for the same split first.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to a file, no window
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detection_types import Detection
from matching import MatchReport, match_detections

IOU_THRESHOLD = 0.5
CUTOFFS = [round(0.05 * i, 2) for i in range(1, 20)]  # 0.05 ... 0.95


def precision_recall_at(tiles: list[dict], cutoff: float) -> tuple[float, float]:
    """Precision and recall over all tiles, counting only detections with confidence >= cutoff.

    Each tile is {"truth": [box, ...], "detections": [{"xyxy": [...], "confidence": ...}, ...]}.
    """
    total = MatchReport(hits=[], misses=[], false_positives=[])
    for tile in tiles:
        kept = [Detection(xyxy=tuple(detection["xyxy"]), confidence=detection["confidence"]) for detection in tile["detections"] if detection["confidence"] >= cutoff]
        truth = tile["truth"]
        report = match_detections(kept, truth, IOU_THRESHOLD)
        total.hits += report.hits
        total.misses += report.misses
        total.false_positives += report.false_positives
    return total.precision, total.recall


            


def f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "val"
    saved = json.loads((ROOT / "output" / f"{split}_detections.json").read_text())
    tiles = saved["tiles"]
    labeled = sum(len(t["truth"]) for t in tiles)

    rows = []
    print(f"{split}: {len(tiles)} tiles, {labeled} labeled craters\n")
    print("cutoff  precision  recall    F1   detections / labeled")
    for cutoff in CUTOFFS:
        precision, recall = precision_recall_at(tiles, cutoff)
        kept = sum(d["confidence"] >= cutoff for t in tiles for d in t["detections"])
        rows.append((cutoff, precision, recall, f1(precision, recall), kept / labeled))
        print(f"{cutoff:5.2f}   {precision:8.3f}  {recall:6.3f}  {rows[-1][3]:.3f}   {rows[-1][4]:.2f}")

    best = max(rows, key=lambda r: r[3])
    print(f"\nbest F1 on {split}: {best[3]:.3f} at cutoff {best[0]:.2f}")

    figure, (left, right) = plt.subplots(1, 2, figsize=(11, 4.5))
    left.plot([r[0] for r in rows], [r[1] for r in rows], label="precision")
    left.plot([r[0] for r in rows], [r[2] for r in rows], label="recall")
    left.plot([r[0] for r in rows], [r[3] for r in rows], label="F1", linewidth=2.5)
    left.axvline(best[0], color="gray", linestyle="--")
    left.set(xlabel="confidence cutoff", ylim=(0, 1), title="Scores by cutoff")
    left.legend()
    right.plot([r[2] for r in rows], [r[1] for r in rows], marker="o")
    right.set(xlabel="recall", ylabel="precision", title="Precision against recall")
    figure.tight_layout()
    out_path = ROOT / "output" / f"{split}_threshold_curve.png"
    figure.savefig(out_path, dpi=120)
    print(f"saved {out_path}")


if __name__ == "__main__":
    main()
