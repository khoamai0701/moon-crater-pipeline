"""Precision and recall over the whole test split, pooled across tiles."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download, snapshot_download
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import CONFIDENCE_CUTOFF
from detection import detect
from labels import load_yolo_labels
from matching import MatchReport, match_detections

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
MODEL_REPO = "mvdelibas/ay-krater-lro-wac-yolo11s-v1"
CONF = CONFIDENCE_CUTOFF
IOU_THRESHOLD = 0.5


def main() -> None:
    data_dir = Path(
        snapshot_download(
            DATASET_REPO,
            repo_type="dataset",
            allow_patterns=["images/test/*", "labels/test/*"],
        )
    )
    weights_path = hf_hub_download(MODEL_REPO, "ay_krater_yolo11s.pt")

    image_paths = sorted((data_dir / "images" / "test").glob("*.jpg"))
    if not image_paths:
        raise SystemExit("no test images found")

    total = MatchReport(hits=[], misses=[], false_positives=[])
    without_label_file = 0

    for number, image_path in enumerate(image_paths, start=1):
        label_path = data_dir / "labels" / "test" / f"{image_path.stem}.txt"
        with Image.open(image_path) as img:
            width, height = img.size

        if label_path.exists():
            ground_truth = load_yolo_labels(str(label_path), width, height)
        else:
            ground_truth = []
            without_label_file += 1

        detections = detect(str(image_path), weights_path, conf=CONF)
        report = match_detections(detections, ground_truth, IOU_THRESHOLD)

        total.hits += report.hits
        total.misses += report.misses
        total.false_positives += report.false_positives

        if number % 50 == 0:
            print(f"processed {number}/{len(image_paths)}", flush=True)

    print(f"tiles: {len(image_paths)} (without a label file: {without_label_file})")
    print(f"confidence >= {CONF}, IoU >= {IOU_THRESHOLD}")
    print(f"hits: {len(total.hits)}")
    print(f"misses: {len(total.misses)}")
    print(f"false positives: {len(total.false_positives)}")
    print(f"precision: {total.precision:.3f}")
    print(f"recall: {total.recall:.3f}")


if __name__ == "__main__":
    main()
