"""Producer: add one pending job to the tiles table for every test tile."""
from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg
from huggingface_hub import snapshot_download

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")

INSERT_SQL = """
    INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px)
    VALUES(%(image_path)s, %(center_lat)s, %(center_lon)s, %(m_per_px)s)
    ON CONFLICT(image_path) DO NOTHING
"""


def load_tiles() -> list[dict]:
    """One dict per test tile, with keys named after the table's columns."""
    data_dir = Path(
        snapshot_download(
            DATASET_REPO,
            repo_type="dataset",
            allow_patterns=["images/test/*", "meta.jsonl"],
        )
    )

    # The dataset's field names are Turkish: dosya = file,
    # merkez_enlem = center latitude, merkez_boylam_E = center longitude (east).
    with open(data_dir / "meta.jsonl") as f:
        meta = {row["dosya"]: row for row in map(json.loads, f)}

    tiles = []
    for image in sorted((data_dir / "images" / "test").glob("*.jpg")):
        # Relative to the dataset, so it's the same on every machine.
        image_path = image.relative_to(data_dir).as_posix()
        row = meta[image_path]
        tiles.append(
            {
                "image_path": image_path,
                "center_lat": row["merkez_enlem"],
                "center_lon": row["merkez_boylam_E"],
                "m_per_px": row["m_per_px"],
            }
        )
    return tiles


def main() -> None:
    if not INSERT_SQL.strip():
        raise SystemExit("INSERT_SQL is empty: write it first")

    tiles = load_tiles()
    if not tiles:
        raise SystemExit("no test tiles found")

    # Leaving the "with" block commits everything; an error rolls it all back.
    with psycopg.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.executemany(INSERT_SQL, tiles)
        inserted = cur.rowcount

    print(f"tiles: {len(tiles)}, inserted: {inserted}, skipped: {len(tiles) - inserted}")


if __name__ == "__main__":
    main()
