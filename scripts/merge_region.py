"""Merge a region's tile results into one crater list, and draw before and after."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import psycopg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from merging import MixedModels, single_model_id, to_region_box

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")
NAME = "region_0N_295E"


def draw(image: Image.Image, boxes: list, path: Path) -> None:
    picture = image.convert("RGB")
    pen = ImageDraw.Draw(picture)
    for box in boxes:
        pen.rectangle(box, outline=(255, 0, 0), width=2)
    picture.save(path)


def main() -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        rows = conn.execute(
            "SELECT status, x_offset, y_offset, result, model_id FROM tiles WHERE source_image = %s",
            [NAME],
        ).fetchall()
    unfinished = sum(status != "done" for status, *_ in rows)
    if not rows or unfinished:
        raise SystemExit(f"{NAME}: {len(rows)} tiles, {unfinished} not done")

    # Boxes from two different models must not be merged as if one model made them.
    try:
        model = single_model_id([model_id for *_, model_id in rows])
    except MixedModels as error:
        raise SystemExit(f"{NAME}: {error}. Re-run the region with one model.")
    print(f"model: {model or 'not recorded (tiles finished before model_id existed)'}")

    image = Image.open(ROOT / "data" / "regions" / f"{NAME}.png")
    before, after = [], []
    for _, x_offset, y_offset, result, _ in rows:
        for crater in result:
            x1, y1, x2, y2 = crater["xyxy"]
            before.append((x1 + x_offset, y1 + y_offset, x2 + x_offset, y2 + y_offset))
            box = to_region_box(crater["xyxy"], x_offset, y_offset, image.width)
            if box is not None:
                after.append({"xyxy": box, "confidence": crater["confidence"]})

    out_dir = ROOT / "output"
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"{NAME}_craters.json").write_text(json.dumps(after))
    draw(image, before, out_dir / f"{NAME}_before.png")
    draw(image, [c["xyxy"] for c in after], out_dir / f"{NAME}_after.png")
    print(f"before: {len(before)}, after: {len(after)}; pictures are in {out_dir}")


if __name__ == "__main__":
    main()
