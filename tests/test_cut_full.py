"""The full cut: safe to stop and rerun, and its checker notices each kind of damage. Uses a made-up map."""
import fcntl
import os
import shutil
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest
from PIL import Image

import scripts.check_tiles as check_tiles  # first: it makes cut_band importable by its short name
import cut_band
from band_tiles import ROWS, tile_center, tiles_in_row
from cut_band import TREK_WIDTH, lines_needed, tile_name

ROW = 0


@pytest.fixture(scope="module")
def made_up_map():
    """Smooth random hills whose right end continues at the left end, like the real map."""
    _, first, end = lines_needed(tile_center(ROW, 0)[1])
    noise = np.random.default_rng(0).normal(size=(end - first, TREK_WIDTH)).astype(np.float32)
    hills = cv2.GaussianBlur(np.pad(noise, ((0, 0), (64, 64)), mode="wrap"), (0, 0), 6)[:, 64:-64]
    return np.clip(128 + hills * 40 / hills.std(), 0, 255).astype(np.uint8), first


@pytest.fixture
def here(monkeypatch, made_up_map):
    """Use the made-up map, and threads in place of processes, so that the patches count everywhere."""
    monkeypatch.setattr(cut_band, "load_row", lambda row: made_up_map)
    monkeypatch.setattr(cut_band, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(check_tiles, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(os, "getppid", os.getpid)


@pytest.fixture
def three_tiles(here, monkeypatch):
    monkeypatch.setattr(cut_band, "tiles_in_row", lambda row: 3)


def names(folder):
    return sorted(path.name for path in folder.iterdir())


THREE = [tile_name(ROW, col) for col in range(3)]


def test_a_second_run_cuts_nothing_and_changes_nothing(three_tiles, tmp_path):
    out = tmp_path / "tiles"
    assert cut_band.cut_full([ROW], out) == 3 and names(out) == THREE
    before = [(out / name).stat().st_mtime_ns for name in THREE]
    assert cut_band.cut_full([ROW], out) == 0
    assert [(out / name).stat().st_mtime_ns for name in THREE] == before


def test_a_rerun_fills_the_gap_and_removes_leftovers(three_tiles, tmp_path):
    out = tmp_path / "tiles"
    cut_band.cut_full([ROW], out)
    whole = (out / THREE[1]).read_bytes()
    (out / THREE[1]).unlink()
    (out / f".{THREE[1]}.part").write_bytes(whole[:1000])  # what a killed run leaves behind
    assert cut_band.cut_full([ROW], out) == 1
    assert names(out) == THREE and (out / THREE[1]).read_bytes() == whole


def test_a_failure_while_writing_leaves_no_file(tmp_path, monkeypatch):
    def half(self, path, **_):
        path.write_bytes(b"half")
        raise OSError("disk full")
    monkeypatch.setattr(Image.Image, "save", half)
    with pytest.raises(OSError):
        cut_band.save_whole(Image.new("L", (640, 640)), tmp_path / THREE[0])
    assert names(tmp_path) == []


def test_two_cuts_into_one_folder_are_refused(three_tiles, tmp_path):
    with open(tmp_path / "tiles.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match="another cut"):
            cut_band.cut_full([ROW], tmp_path / "tiles")


def test_a_worker_stops_when_the_main_program_is_gone(three_tiles, tmp_path):
    with pytest.raises(SystemExit):
        cut_band.cut_row(ROW, tmp_path, parent=-1)
    assert names(tmp_path) == []


def test_every_tile_name_in_the_full_run_is_different():
    every = {tile_name(row, col) for row in range(ROWS) for col in range(tiles_in_row(row))}
    assert len(every) == 26_166


@pytest.fixture(scope="module")
def good_row(made_up_map, tmp_path_factory):
    folder = tmp_path_factory.mktemp("good")
    strip, top = made_up_map
    for col in range(tiles_in_row(ROW)):
        cut_band.save_whole(cut_band.cut(strip, top, *tile_center(ROW, col)), folder / tile_name(ROW, col))
    return folder


def shifted(folder, name, px):
    image = np.asarray(Image.open(folder / name))
    Image.fromarray(np.roll(image, px, axis=1)).save(folder / name)


DAMAGE = {
    "none": (lambda f: None, []),
    "missing": (lambda f: (f / tile_name(0, 9)).unlink(), ["tiles there"]),
    "a copy named 2": (lambda f: shutil.copy(f / tile_name(0, 9), f / "r00_c009 2.png"), ["extra files"]),
    "unfinished file": (lambda f: (f / ".r00_c009.png.part").write_bytes(b"x"), ["extra files"]),
    "cut short": (lambda f: (f / tile_name(0, 9)).write_bytes((f / tile_name(0, 9)).read_bytes()[:50_000]), ["open and are"]),
    "wrong size": (lambda f: Image.new("L", (640, 639)).save(f / tile_name(0, 9)), ["open and are"]),
    "blank": (lambda f: Image.new("L", (640, 640)).save(f / tile_name(0, 9)), ["blank tiles", "everywhere else"]),
    "the same tile twice": (lambda f: shutil.copy(f / tile_name(0, 9), f / tile_name(0, 50)), ["identical tiles", "everywhere else"]),
    "moved 2 px at 180": (lambda f: shifted(f, tile_name(0, 0), 2), ["turned map", "beside 180"]),
    "moved 2 px elsewhere": (lambda f: shifted(f, tile_name(0, 90), 2), ["everywhere else"]),
}


@pytest.mark.parametrize("damage", DAMAGE)
def test_the_checker_notices(damage, here, good_row, tmp_path, capsys):
    do, expected = DAMAGE[damage]
    folder = tmp_path / "tiles"
    shutil.copytree(good_row, folder)
    do(folder)
    failed = check_tiles.check([ROW], folder, good_row)
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("  FAIL")]
    # "old strip tiles" fails for every damaged tile, as it should.
    others = [line for line in lines if "old strip tiles" not in line]
    changed = damage not in ("none", "a copy named 2", "unfinished file")
    assert len(lines) - len(others) == changed and failed == len(lines)
    if damage in ("cut short", "wrong size", "missing"):
        others = [line for line in others if "tiles across 180" not in line]  # that check needs the whole row
        if damage == "missing":
            others = [line for line in others if "open and are" not in line]
    assert len(others) == len(expected) and all(text in line for text, line in zip(expected, others)), others
