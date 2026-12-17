"""Check who may claim a tile and who may save it. Needs the Postgres container."""
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import worker


def params(worker_id: str, **extra) -> dict:
    return {
        "worker_id": worker_id,
        "lease_seconds": worker.LEASE_SECONDS,
        "max_attempts": worker.MAX_ATTEMPTS,
        **extra,
    }


def add_tiles(conn, *paths: str) -> None:
    for path in paths:
        conn.execute(
            "INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px)"
            " VALUES (%s, 0, 0, 100)",
            [path],
        )


def test_a_worker_that_lost_its_claim_cannot_save(database):
    with psycopg.connect(database, autocommit=True) as conn:
        add_tiles(conn, "a.png")

        # A claims the tile, stalls past its lease, and B takes it over.
        tile_id = conn.execute(worker.CLAIM_SQL, params("A")).fetchone()[0]
        conn.execute("UPDATE tiles SET claimed_at = now() - interval '1 hour'")
        conn.execute(worker.CLAIM_SQL, params("B"))

        # A wakes up and tries both ways of saving.
        late = params("A", id=tile_id, result=Jsonb([]), error="woke up late")
        rows_changed_by_done = conn.execute(worker.DONE_SQL, late).rowcount
        rows_changed_by_failed = conn.execute(worker.FAILED_SQL, late).rowcount

        status, claimed_by = conn.execute("SELECT status, claimed_by FROM tiles").fetchone()

        assert rows_changed_by_done == 0
        assert rows_changed_by_failed == 0
        assert status == "processing"
        assert claimed_by == "B"


def test_two_workers_claiming_at_once_get_different_tiles(database):
    with psycopg.connect(database, autocommit=True) as conn:
        add_tiles(conn, "a.png", "b.png")

    with psycopg.connect(database) as a, psycopg.connect(database) as b:
        # If B has to wait for A, give up after 3 seconds and fail the test.
        b.execute("SET statement_timeout = '3s'")

        # Neither connection commits, so A's claim is still in progress when B claims.
        first_id = a.execute(worker.CLAIM_SQL, params("A")).fetchone()[0]
        second_id = b.execute(worker.CLAIM_SQL, params("B")).fetchone()[0]

        assert first_id != second_id
    

def test_worker_downloads_the_dataset_only_for_dataset_tiles(database, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("downloaded the dataset for a region tile")

    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px,"
            " source_image, x_offset, y_offset)"
            " VALUES ('regions/r/x0000_y0000.png', 0, 0, 100, 'r', 0, 0)"
        )

    monkeypatch.setattr(worker, "DATABASE_URL", database)
    monkeypatch.setattr(worker, "snapshot_download", forbidden)
    monkeypatch.setattr(worker, "hf_hub_download", lambda *a, **k: "no-weights")
    monkeypatch.setattr(worker, "find_craters", lambda *a: [])
    monkeypatch.setattr(sys, "argv", ["worker.py"])
    worker.dataset_dir.cache_clear()
    worker.main()

    with psycopg.connect(database) as conn:
        assert conn.execute("SELECT status FROM tiles").fetchone()[0] == "done"
