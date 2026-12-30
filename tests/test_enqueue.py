"""Filling the queue can die halfway and be run again: no tile is lost or added twice. Needs Postgres."""
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import enqueue
import enqueue_region
from band_tiles import ROWS, tile_center, tiles_in_row

TOTAL = 26_166


def band_rows() -> list[dict]:
    rows = []
    for row in range(ROWS):
        for col in range(tiles_in_row(row)):
            lon, lat = tile_center(row, col)
            rows.append({"image_path": f"full_tiles/r{row:02d}_c{col:03d}.png", "center_lat": lat, "center_lon": lon % 360, "m_per_px": 100,
                         "source_image": None, "x_offset": None, "y_offset": None})
    return rows


def fill(url: str, sql: str, commit_each: bool) -> None:
    """Every tile, 1,000 at a time. commit_each: every batch is saved at once; otherwise all or nothing."""
    rows = band_rows()
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        for i in range(0, len(rows), 1000):
            cur.executemany(sql, rows[i:i + 1000])
            if commit_each:
                conn.commit()


FILL_IN_A_PROCESS = """
import sys, time
sys.path[:0] = [{root!r}, {tests!r}]
import test_enqueue as t
real = t.psycopg.Cursor.executemany
def slow(self, *args):  # leaves time to be killed between batches
    real(self, *args)
    print("batch", flush=True)
    time.sleep(0.1)
t.psycopg.Cursor.executemany = slow
t.fill({url!r}, t.enqueue_region.INSERT_SQL, {commit_each})
"""


def fill_and_die(url: str, commit_each: bool, batches: int = 8) -> None:
    code = FILL_IN_A_PROCESS.format(root=str(ROOT), tests=str(ROOT / "tests"), url=url, commit_each=commit_each)
    process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    for _ in range(batches):
        assert process.stdout.readline() == "batch\n"
    process.kill()
    process.wait()


def counts(url: str) -> tuple[int, int]:
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT count(*), count(DISTINCT image_path) FROM tiles").fetchone()


@pytest.mark.parametrize("commit_each", [True, False])
def test_filling_that_died_halfway_can_be_run_again(database, commit_each):
    fill_and_die(database, commit_each)
    time.sleep(0.5)  # let Postgres notice that the program is gone
    left, _ = counts(database)
    assert (7000 <= left < TOTAL) if commit_each else left == 0
    fill(database, enqueue_region.INSERT_SQL, commit_each)
    assert counts(database) == (TOTAL, TOTAL)
    fill(database, enqueue_region.INSERT_SQL, commit_each)  # once more, with everything already there
    assert counts(database) == (TOTAL, TOTAL)


@pytest.mark.parametrize("sql", [enqueue.INSERT_SQL, enqueue_region.INSERT_SQL])
def test_filling_again_does_not_reset_a_finished_tile(database, sql):
    first = band_rows()[0]
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(sql, first)
        conn.execute("UPDATE tiles SET status = 'done', result = '[]', attempts = 1")
        before = conn.execute("SELECT * FROM tiles").fetchall()
        conn.execute(sql, first)
        assert conn.execute("SELECT * FROM tiles").fetchall() == before


def test_the_table_itself_refuses_a_second_copy(database):
    """Even a filling script that forgets ON CONFLICT cannot add a tile twice."""
    plain = enqueue_region.INSERT_SQL.split("ON CONFLICT")[0]
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(plain, band_rows()[0])
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(plain, band_rows()[0])
