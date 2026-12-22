"""Turn saved val detections into small per-tile count files for the gate's tests.

Each fixture keeps only (hits, detections, labels) per val tile, at one cutoff and the
20 px size floor. No images and no boxes, so the files are tiny and CI can run the real
bootstrap on them. Needs the local output/ files, so this runs on the Mac, not in CI.

    python scripts/make_gate_fixtures.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from bootstrap_compare import load_val, tile_counts  # load_val refuses anything but val

OUT_DIR = ROOT / "tests" / "fixtures" / "gate"
MIN_SIZE = 20

# name, detections file, that model's own best val cutoff (from docs/finetune_plan.md)
FIXTURES = [
    ("live_original_640", "val_detections.json", 0.30,
     "The live model: published original, 640 px."),
    ("rejected_lr0.001_640", "val_detections_seed0_img640_best_640.json", 0.20,
     "Control A, lr0=0.001, 640 px: the unstable recipe, retired."),
    ("rejected_960", "val_detections_seed0_img960_lr0.0001_best_960.json", 0.25,
     "Targeted run, lr0=0.0001, 960 px: missed the adoption bar."),
]


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, file, cutoff, description in FIXTURES:
        tiles = load_val(ROOT / "output" / file)
        names = sorted(tiles)
        counts = [list(tile_counts(tiles[n], cutoff, MIN_SIZE)) for n in names]
        fixture = {
            "description": description,
            "split": "val",
            "source_file": file,
            "cutoff": cutoff,
            "min_size_px": MIN_SIZE,
            "columns": ["hits", "detections", "labels"],
            "tiles": names,
            "counts": counts,
        }
        (OUT_DIR / f"{name}.json").write_text(json.dumps(fixture, separators=(",", ":")))
        hits, detections, labels = (sum(c[i] for c in counts) for i in range(3))
        print(f"{name}: {len(names)} tiles, F1 {2 * hits / (detections + labels):.4f}, "
              f"detections/labeled {detections / labels:.3f}")


if __name__ == "__main__":
    main()
