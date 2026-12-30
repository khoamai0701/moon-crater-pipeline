"""Filling the queue for the full run. The tests with a database need Postgres."""
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest

import scripts.enqueue_band as band
from band_tiles import owner

ROOT = Path(__file__).resolve().parent.parent
TILES = band.expected_tiles()
NAMES = {tile["image_path"] for tile in TILES}


@pytest.fixture
def folder(tmp_path):
    """A folder with an empty file for every tile."""
    for name in NAMES:
        (tmp_path / Path(name).name).touch()
    return tmp_path


def run(url, folder, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(band, "FULL", folder)
    band.main()


def rows(url):
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT * FROM tiles ORDER BY id").fetchall()


def test_the_list_is_every_tile_once_with_its_own_center():
    assert len(TILES) == len(NAMES) == 26_166
    for tile in TILES:
        assert 0 <= tile["center_lon"] < 360
        row, col = owner((tile["center_lon"] + 180) % 360 - 180, tile["center_lat"])
        assert tile["image_path"] == f"full_tiles/r{row:02d}_c{col:03d}.png"


def test_a_wrong_number_of_tiles_is_an_error(monkeypatch):
    monkeypatch.setattr(band, "ROWS", 84)
    with pytest.raises(SystemExit, match="expected 26166"):
        band.expected_tiles()


def test_no_database_named_is_an_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="no default"):
        band.main()


def test_filling_twice_changes_nothing(database, folder, monkeypatch, capsys):
    run(database, folder, monkeypatch)
    before = rows(database)
    assert len(before) == 26_166 and "inserted: 26166, skipped: 0" in capsys.readouterr().out
    run(database, folder, monkeypatch)
    assert rows(database) == before and "inserted: 0, skipped: 26166" in capsys.readouterr().out


@pytest.mark.parametrize("damage, message", [
    (lambda f: (f / "r00_c000.png").unlink(), "1 tiles missing"),
    (lambda f: (f / "r00_c000 2.png").touch(), "1 unexpected"),
])
def test_wrong_files_stop_it_before_anything_is_added(damage, message, database, folder, monkeypatch):
    damage(folder)
    with pytest.raises(SystemExit, match=message):
        run(database, folder, monkeypatch)
    assert rows(database) == []


def test_a_queue_with_other_tiles_is_left_alone(database, folder, monkeypatch):
    """For example the crater database, or tiles added earlier under another folder name."""
    with psycopg.connect(database) as conn:
        conn.execute(band.INSERT_SQL, {**TILES[0], "image_path": "tiles/r00_c000.png"})
    before = rows(database)
    with pytest.raises(SystemExit, match="Nothing was added"):
        run(database, folder, monkeypatch)
    assert rows(database) == before


KILLED = """
import sys, time
sys.path.insert(0, {root!r})
import psycopg
import scripts.enqueue_band as band
real = psycopg.Cursor.executemany
def slow(self, *args):
    print("batch", flush=True)
    real(self, *args)
    time.sleep(0.05)
psycopg.Cursor.executemany = slow
with psycopg.connect({url!r}, autocommit=True) as conn:
    band.fill(conn, band.expected_tiles())
"""


def test_killed_halfway_then_run_again(database, folder, monkeypatch):
    process = subprocess.Popen([sys.executable, "-c", KILLED.format(root=str(ROOT), url=database)], stdout=subprocess.PIPE, text=True)
    for _ in range(8):
        assert process.stdout.readline() == "batch\n"
    process.kill()
    process.wait()
    time.sleep(0.5)  # let Postgres notice that the program is gone
    left = rows(database)
    assert 7000 <= len(left) < 26_166 and len(left) % 1000 == 0  # whole batches only
    run(database, folder, monkeypatch)
    after = rows(database)
    assert len(after) == 26_166 and after[:len(left)] == left
