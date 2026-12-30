"""Producer: add one pending job for every tile of the full run, 45 S to 45 N.

    DATABASE_URL=... python scripts/enqueue_band.py     # safe to stop and to run again

There is no default database, so that it can't fill the wrong one by accident.
Exits with an error unless the queue holds exactly the expected tiles. Start no worker before that.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from band_tiles import ROWS, tile_center, tiles_in_row
from cut_band import FULL, tile_name
from enqueue import INSERT_SQL
from latitude import M_PER_PX

FOLDER = "full_tiles"  # never change this during a run: another name would add every tile again
TOTAL = 26_166
BATCH = 1000


def expected_tiles() -> list[dict]:
    """One dict per tile, with keys named after the table's columns."""
    tiles = []
    for row in range(ROWS):
        for col in range(tiles_in_row(row)):
            lon, lat = tile_center(row, col)
            tiles.append({"image_path": f"{FOLDER}/{tile_name(row, col)}", "center_lat": lat,
                          "center_lon": lon % 360, "m_per_px": M_PER_PX})  # the table wants 0 to 360 east
    names = {tile["image_path"] for tile in tiles}
    if len(tiles) != TOTAL or len(names) != TOTAL:
        raise SystemExit(f"expected {TOTAL} different tiles, got {len(tiles)} with {len(names)} names")
    return tiles


def compare(found: set[str], expected: set[str], where: str) -> None:
    """Stop unless both sets are the same. For the files, for the queue, and later for the names in S3."""
    missing, extra = sorted(expected - found), sorted(found - expected)
    if missing or extra:
        raise SystemExit(f"{where}: {len(missing)} tiles missing {missing[:3]}, {len(extra)} unexpected {extra[:3]}")
    print(f"{where}: exactly the {len(expected)} expected tiles")


def file_names(folder: Path) -> set[str]:
    return {f"{FOLDER}/{path.name}" for path in folder.iterdir() if path.name != ".DS_Store"}


def queue_names(conn: psycopg.Connection) -> set[str]:
    return {path for (path,) in conn.execute("SELECT image_path FROM tiles")}


def fill(conn: psycopg.Connection, tiles: list[dict]) -> int:
    """Add the tiles that are not there yet, saving every batch. Returns how many were added."""
    expected = {tile["image_path"] for tile in tiles}
    others = queue_names(conn) - expected
    if others:
        raise SystemExit(f"this queue already holds {len(others)} other tiles, such as {min(others)}: wrong database? Nothing was added")
    added = 0
    for start in range(0, len(tiles), BATCH):
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(INSERT_SQL, tiles[start:start + BATCH])
            added += cur.rowcount
    return added


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("set DATABASE_URL first: this script has no default database")

    tiles = expected_tiles()
    expected = {tile["image_path"] for tile in tiles}
    compare(file_names(FULL), expected, "files")
    with psycopg.connect(url, autocommit=True) as conn:
        added = fill(conn, tiles)
        print(f"tiles: {len(tiles)}, inserted: {added}, skipped: {len(tiles) - added}")
        compare(queue_names(conn), expected, "queue")


if __name__ == "__main__":
    main()
