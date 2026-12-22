"""Check when a worker with nothing to claim may quit. Needs the Postgres container."""
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import worker

# The real worker loop with a stand-in for the model, checking the queue often.
FAST_WORKER = """
import sys, worker
worker.snapshot_download = lambda *a, **k: "."
worker.weights_path = lambda: "no-weights"
worker.find_craters = lambda *a, **k: []
worker.WAIT_SECONDS = 0.1
sys.argv = ["worker.py"]
worker.main()
"""


def add_tile(conn, path: str, status: str, attempts: int = 0) -> None:
    conn.execute(
        "INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px, status, attempts,"
        " claimed_by, claimed_at, result)"
        " VALUES (%(path)s, 0, 0, 100, %(status)s, %(attempts)s,"
        " CASE WHEN %(status)s = 'processing' THEN 'other-worker' END,"
        " CASE WHEN %(status)s = 'processing' THEN now() END,"
        " CASE WHEN %(status)s = 'done' THEN '[]'::jsonb END)",
        {"path": path, "status": status, "attempts": attempts},
    )


def start_worker(url: str) -> subprocess.Popen:
    env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": str(ROOT / "scripts")}
    return subprocess.Popen([sys.executable, "-c", FAST_WORKER], env=env, cwd=ROOT)


@pytest.mark.parametrize(
    "statuses, expected",
    [
        ([], True),
        (["done", "done"], True),
        (["done", "failed"], True),  # a failed tile is final: waiting would never end
        (["done", "processing"], False),
        (["processing", "failed"], False),
    ],
)
def test_should_quit(database, statuses, expected):
    with psycopg.connect(database, autocommit=True) as conn:
        for number, status in enumerate(statuses):
            add_tile(conn, f"{number}.png", status)
        assert worker.should_quit(conn) is expected


def test_a_tile_being_claimed_right_now_is_not_finished(database):
    """Another worker's claim statement has started but has not been saved yet."""
    with psycopg.connect(database, autocommit=True) as conn:
        add_tile(conn, "a.png", "pending")
        claim = {
            "worker_id": "other-worker",
            "lease_seconds": worker.LEASE_SECONDS,
            "max_attempts": worker.MAX_ATTEMPTS,
        }
        with psycopg.connect(database) as other:
            other.execute(worker.CLAIM_SQL, claim)  # not committed

            assert conn.execute(worker.CLAIM_SQL, claim).fetchone() is None
            assert worker.should_quit(conn) is False


def test_a_worker_waits_for_a_dead_workers_tile_and_recovers_it(database):
    with psycopg.connect(database, autocommit=True) as conn:
        add_tile(conn, "stuck.png", "processing", attempts=1)  # its worker just died
        add_tile(conn, "free.png", "pending")

        survivor = start_worker(database)
        try:
            deadline = time.time() + 60
            while time.time() < deadline and survivor.poll() is None:
                if conn.execute("SELECT status FROM tiles WHERE image_path = 'free.png'").fetchone() == ("done",):
                    break
                time.sleep(0.1)

            time.sleep(1)  # about ten checks of the queue
            assert survivor.poll() is None, "the worker quit while a tile was still processing"

            # Skip the 5-minute wait by making the claim look old.
            conn.execute("UPDATE tiles SET claimed_at = now() - interval '1 hour' WHERE status = 'processing'")
            assert survivor.wait(timeout=30) == 0
        finally:
            survivor.kill()
            survivor.wait()

        rows = conn.execute("SELECT image_path, status, attempts FROM tiles ORDER BY image_path").fetchall()
        assert rows == [("free.png", "done", 1), ("stuck.png", "done", 2)]


def test_a_worker_does_not_wait_forever_for_a_tile_with_no_attempts_left(database):
    with psycopg.connect(database, autocommit=True) as conn:
        add_tile(conn, "hopeless.png", "processing", attempts=worker.MAX_ATTEMPTS)
        conn.execute("UPDATE tiles SET claimed_at = now() - interval '1 hour'")

        last = start_worker(database)
        try:
            assert last.wait(timeout=60) == 0
        finally:
            last.kill()
            last.wait()

        assert conn.execute("SELECT status FROM tiles").fetchone() == ("failed",)
