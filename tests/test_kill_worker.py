"""Kill a real worker while it holds a tile, then check that another one recovers it.

Needs the Postgres container. Uses a temporary database and a stand-in for the model.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent

# Runs the real worker loop, with the downloads and the model replaced
# (the model file's hash check has its own test).
# argv[1] is how many seconds "detection" takes.
FAKE_WORKER = """
import sys, time, worker
worker.snapshot_download = lambda *a, **k: "."
worker.weights_path = lambda: "no-weights"
seconds = float(sys.argv[1])
worker.find_craters = lambda *a, **k: time.sleep(seconds) or []
sys.argv = ["worker.py"]
worker.main()
"""


def start_worker(url: str, seconds_per_tile: float) -> subprocess.Popen:
    env = {**os.environ, "DATABASE_URL": url, "PYTHONPATH": str(ROOT / "scripts")}
    return subprocess.Popen(
        [sys.executable, "-c", FAKE_WORKER, str(seconds_per_tile)], env=env, cwd=ROOT
    )


def test_tile_from_a_killed_worker_is_recovered(database):
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px)"
            " VALUES ('a.png', 0, 0, 100), ('b.png', 0, 0, 100)"
        )

        # Worker 1 gets stuck "detecting" its first tile, and is killed there.
        victim = start_worker(database, seconds_per_tile=60)
        try:
            claimed = None
            deadline = time.time() + 60
            while claimed is None and time.time() < deadline:
                time.sleep(0.1)
                claimed = conn.execute(
                    "SELECT id, claimed_by FROM tiles WHERE status = 'processing'"
                ).fetchone()
        finally:
            victim.kill()  # SIGKILL: no chance to clean up
            victim.wait()
        assert claimed, "the first worker never claimed a tile"
        stuck_id, dead_worker = claimed

        # Skip the 5-minute wait by making the claim look old.
        conn.execute(
            "UPDATE tiles SET claimed_at = now() - interval '1 hour' WHERE id = %s", [stuck_id]
        )

        # Worker 2 runs normally until there is nothing left to claim.
        assert start_worker(database, seconds_per_tile=0).wait(timeout=60) == 0

        # One entry per tile: {id: (status, attempts, claimed_by)}
        rows = {
            tile_id: rest
            for tile_id, *rest in conn.execute(
                "SELECT id, status, attempts, claimed_by FROM tiles"
            )
        }
        status, attempts, claimed_by = rows[stuck_id]
        healthy_status, healthy_attempts, _ = rows[2]

        assert status == "done"
        assert attempts == 2
        assert claimed_by != dead_worker

        assert healthy_status == "done"
        assert healthy_attempts == 1
