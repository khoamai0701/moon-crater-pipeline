"""Producer: add one pending job for every tile cut from a region image."""
from __future__ import annotations

import json
import math
import os

import psycopg

from cut_tiles import REGION, TILE, offsets

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")
DATA_DIR = REGION.parent.parent  # data/
MOON_RADIUS_M = 1_737_400

# TODO(human): write the INSERT statement for one region tile.
INSERT_SQL = """
    INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px, source_image, x_offset, y_offset)
    VALUES(%(image_path)s, %(center_lat)s, %(center_lon)s, %(m_per_px)s, %(source_image)s, %(x_offset)s, %(y_offset)s)
    ON CONFLICT(image_path) DO NOTHING
"""


def load_tiles() -> list[dict]:
    """One dict per tile file, with keys named after the table's columns."""
    info = json.loads(REGION.with_suffix(".json").read_text())
    size, m_per_px = info["size"], info["m_per_px"]
    # The image wasn't reprojected, so each pixel is the same number of degrees.
    degrees_per_px = math.degrees(m_per_px / MOON_RADIUS_M)

    tiles = []
    for y in offsets(size):
        for x in offsets(size):
            image = REGION.with_suffix("") / f"x{x:04d}_y{y:04d}.png"
            if not image.exists():
                raise SystemExit(f"missing {image}: run cut_tiles.py first")
            # Distance of the tile's center from the region's center, in pixels.
            east = x + TILE / 2 - size / 2
            south = y + TILE / 2 - size / 2
            tiles.append(
                {
                    "image_path": image.relative_to(DATA_DIR).as_posix(),
                    "source_image": REGION.stem,
                    "x_offset": x,
                    "y_offset": y,
                    "center_lat": info["center_lat"] - south * degrees_per_px,
                    "center_lon": (info["center_lon"] + east * degrees_per_px) % 360,
                    "m_per_px": m_per_px,
                }
            )
    return tiles


def main() -> None:
    if not INSERT_SQL.strip():
        raise SystemExit("INSERT_SQL is empty: write it first")

    tiles = load_tiles()
    with psycopg.connect(DATABASE_URL) as conn, conn.cursor() as cur:
        cur.executemany(INSERT_SQL, tiles)
        inserted = cur.rowcount

    print(f"tiles: {len(tiles)}, inserted: {inserted}, skipped: {len(tiles) - inserted}")


if __name__ == "__main__":
    main()
