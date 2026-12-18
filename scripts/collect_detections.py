"""Run the model once on a split at a very low confidence and save every detection.

Precision and recall at any higher confidence can then be worked out from the file,
without running the model again.

Usage: python scripts/collect_detections.py val
       python scripts/collect_detections.py val --weights runs/control_a/best.pt --imgsz 960
The test split is only for final numbers, so it needs --final.

By default it uses the published model at 640 px and writes output/<split>_detections.json.
With --weights or --imgsz it writes output/<split>_detections_<weights name>_<imgsz>.json
instead (or the path given by --out), so a new model never overwrites the baseline file.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from huggingface_hub import hf_hub_download, snapshot_download
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detection import detect
from labels import load_yolo_labels

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
MODEL_REPO = "mvdelibas/ay-krater-lro-wac-yolo11s-v1"
MODEL_FILE = "ay_krater_yolo11s.pt"
DEFAULT_IMGSZ = 640
LOWEST_CONF = 0.05


def output_name(split: str, weights: str | None, imgsz: int) -> str:
    """The baseline keeps its old name; any other model or image size gets a name of its own."""
    if weights is None and imgsz == DEFAULT_IMGSZ:
        return f"{split}_detections.json"
    if weights is None:
        model = "published"
    else:
        path = Path(weights)
        # Training saves <run name>/weights/best.pt, so name the file after the run, not "weights".
        run = path.parent.parent.name if path.parent.name == "weights" else path.parent.name
        model = f"{run}_{path.stem}"
    return f"{split}_detections_{model}_{imgsz}.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["val", "test"])
    parser.add_argument("--final", action="store_true", help="allow the test split")
    parser.add_argument("--weights", type=Path, default=None,
                        help="a .pt file to use instead of the published model")
    parser.add_argument("--imgsz", type=int, default=DEFAULT_IMGSZ,
                        help="image size the model sees (use the size it was trained at)")
    parser.add_argument("--out", type=Path, default=None, help="where to save the result")
    args = parser.parse_args()
    if args.split == "test" and not args.final:
        raise SystemExit("the test split is only for final numbers: add --final")

    data_dir = Path(
        snapshot_download(
            DATASET_REPO,
            repo_type="dataset",
            allow_patterns=[f"images/{args.split}/*", f"labels/{args.split}/*"],
        )
    )
    if args.weights is not None:
        if not args.weights.is_file():
            raise SystemExit(f"weights file not found: {args.weights}")
        weights = str(args.weights)
    else:
        weights = hf_hub_download(MODEL_REPO, MODEL_FILE)
    images = sorted((data_dir / "images" / args.split).glob("*.jpg"))

    tiles = []
    started = time.time()
    for number, image_path in enumerate(images, start=1):
        with Image.open(image_path) as img:
            width, height = img.size
        label_path = data_dir / "labels" / args.split / f"{image_path.stem}.txt"
        truth = load_yolo_labels(str(label_path), width, height) if label_path.exists() else []
        found = detect(str(image_path), weights, imgsz=args.imgsz, conf=LOWEST_CONF)
        tiles.append(
            {
                "tile": image_path.name,
                "truth": truth,
                "detections": [{"xyxy": list(d.xyxy), "confidence": d.confidence} for d in found],
            }
        )
        if number % 50 == 0:
            print(f"processed {number}/{len(images)}", flush=True)

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    out_path = args.out or out_dir / output_name(args.split, str(args.weights) if args.weights else None, args.imgsz)
    model_name = args.weights.name if args.weights else f"{MODEL_REPO}/{MODEL_FILE}"
    out_path.write_text(json.dumps({"split": args.split, "lowest_conf": LOWEST_CONF, "imgsz": args.imgsz,
                                    "weights": model_name, "tiles": tiles}))

    total = sum(len(t["detections"]) for t in tiles)
    print(f"{len(tiles)} tiles, {sum(len(t['truth']) for t in tiles)} labeled craters, "
          f"{total} detections at confidence >= {LOWEST_CONF}, {time.time() - started:.0f} s")
    print(f"saved {out_path} ({os.path.getsize(out_path) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
