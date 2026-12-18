"""Draw a random sample of "background" false positives on their tiles, to judge by eye.

Red box: the model's detection. Green boxes: the dataset's labeled craters.
A red box on a real crater with no green box means the labels missed it.

Usage: python scripts/show_background.py [how_many]   (after scripts/analyze_val_errors.py)
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

from huggingface_hub import snapshot_download
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
COLUMNS = 5
CELL = 256


def main() -> None:
    how_many = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    mistakes = json.loads((ROOT / "output" / "val_errors.json").read_text())
    background = [m for m in mistakes if m["kind"] == "false_positive" and m["type"] == "background"]
    if not background:
        raise SystemExit("no background errors found")
    chosen = random.Random(0).sample(background, min(how_many, len(background)))
    print(f"{len(background)} background errors in all; showing {len(chosen)} chosen at random")

    data_dir = Path(
        snapshot_download(DATASET_REPO, repo_type="dataset",
                          allow_patterns=["images/val/*", "labels/val/*"], local_files_only=True)
    )
    sys.path.insert(0, str(ROOT))
    from labels import load_yolo_labels

    cells = []
    for m in chosen:
        image = Image.open(data_dir / "images" / "val" / m["tile"]).convert("RGB")
        truth = load_yolo_labels(
            str(data_dir / "labels" / "val" / m["tile"].replace(".jpg", ".txt")), *image.size
        )
        x1, y1, x2, y2 = m["box"]
        half = max(1.5 * max(x2 - x1, y2 - y1), 80)  # show some surroundings
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        left, top = round(cx - half), round(cy - half)
        crop = Image.new("RGB", (round(2 * half), round(2 * half)))
        crop.paste(image.crop((left, top, left + crop.width, top + crop.height)), (0, 0))
        pen = ImageDraw.Draw(crop)
        for gx1, gy1, gx2, gy2 in truth:
            pen.rectangle((gx1 - left, gy1 - top, gx2 - left, gy2 - top), outline=(0, 255, 0))
        pen.rectangle((x1 - left, y1 - top, x2 - left, y2 - top), outline=(255, 0, 0), width=2)
        cell = crop.resize((CELL, CELL), Image.Resampling.LANCZOS)
        ImageDraw.Draw(cell).text(
            (4, 4), f"{m['tile'][4:-4]}  conf {m['confidence']:.2f}  {round(x2 - x1)}px", fill=(255, 255, 0)
        )
        cells.append(cell)

    rows = -(-len(cells) // COLUMNS)
    sheet = Image.new("RGB", (COLUMNS * CELL, rows * CELL))
    for i, cell in enumerate(cells):
        sheet.paste(cell, ((i % COLUMNS) * CELL, (i // COLUMNS) * CELL))
    out = ROOT / "output" / "background_samples.png"
    sheet.save(out)
    print(f"saved {out}")
    subprocess.run(["open", str(out)])


if __name__ == "__main__":
    main()
