"""Draw one tile's saved detections (red) and answer-key craters (green).

Usage: python scripts/show_tile.py lay_test_0000
"""
import os
import subprocess
import sys
from pathlib import Path

import cv2
import psycopg
from huggingface_hub import hf_hub_download

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from labels import load_yolo_labels

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")

if len(sys.argv) != 2:
    raise SystemExit(__doc__)
name = Path(sys.argv[1]).stem

with psycopg.connect(DATABASE_URL) as conn:
    row = conn.execute(
        "SELECT status, result FROM tiles WHERE image_path = %s", [f"images/test/{name}.jpg"]
    ).fetchone()
if row is None or row[0] != "done":
    raise SystemExit(f"{name}: " + ("not in the table" if row is None else f"status is {row[0]}"))

image = cv2.imread(hf_hub_download(DATASET_REPO, f"images/test/{name}.jpg", repo_type="dataset"))
height, width = image.shape[:2]
# The dataset has no label file for a tile without craters.
try:
    label_path = hf_hub_download(DATASET_REPO, f"labels/test/{name}.txt", repo_type="dataset")
    truth = load_yolo_labels(label_path, width, height)
except Exception as error:
    print(f"no answer key loaded: {error!r}")
    truth = []

# Colors are BGR.
for boxes, color in ((truth, (0, 255, 0)), ([d["xyxy"] for d in row[1]], (0, 0, 255))):
    for box in boxes:
        x1, y1, x2, y2 = (round(v) for v in box)
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 1)

os.makedirs("output", exist_ok=True)
out_path = f"output/{name}.png"
cv2.imwrite(out_path, image)
print(f"{len(row[1])} detected (red), {len(truth)} in answer key (green): {out_path}")
subprocess.run(["open", out_path])
