"""The Trek downloader against a fake server that misbehaves on purpose. No network, no waiting."""
import http.client
import io
import socket

import numpy as np
import pytest
from PIL import Image

import scripts.download_trek as dt

NOISE = np.random.default_rng(0)
PICTURES = {}


def jpeg(piece):
    if piece not in PICTURES:
        buffer = io.BytesIO()
        Image.fromarray(NOISE.integers(0, 255, (256, 256), np.uint8)).save(buffer, "JPEG", quality=80)
        PICTURES[piece] = buffer.getvalue()
    return PICTURES[piece]


class Server:
    """script: {(row, col): [answers]}. An answer is a status or a kind of trouble; then 200."""

    def __init__(self, script=()):
        self.script, self.now, self.sleeps, self.asked = dict(script), 0.0, [], []

    def sleep(self, seconds):
        self.now += seconds
        self.sleeps.append(seconds)

    def request(self, method, path, headers):
        self.piece = tuple(int(v) for v in path[:-4].split("/")[-2:])
        answers = self.script.get(self.piece, [])
        self.answer = answers.pop(0) if answers else 200
        if self.answer == "offline":
            raise socket.gaierror(8, "name not known")
        self.asked.append((self.now, self.piece))

    def getresponse(self):
        return self

    @property
    def status(self):
        return self.answer if isinstance(self.answer, int) else 200

    def read(self):
        if self.answer == "drop":
            raise http.client.IncompleteRead(b"x")
        return {200: jpeg(self.piece), "cut": jpeg(self.piece)[:900], "html": b"<html>oops"}.get(self.answer, b"")

    def getheader(self, name):
        return "7" if self.answer == 429 else None

    def close(self):
        pass


def run(out, script=(), rows=(0, 1)):
    server = Server(script)
    downloader = dt.Downloader(lambda: server, server.sleep, lambda: server.now)
    return dt.download(list(rows), out, downloader, cols=4), server, downloader


def test_trouble_is_retried_and_the_result_is_complete(tmp_path):
    failed, server, downloader = run(tmp_path, {(0, 1): [500, "drop"], (0, 2): ["html", "cut"], (1, 1): [429]})
    assert failed == 0 and dt.check([0, 1], tmp_path, 4) == 0
    assert 7 in server.sleeps and downloader.gap == pytest.approx(2 / 3)  # waits as asked, then half speed


def test_never_faster_than_three_per_second(tmp_path):
    _, server, _ = run(tmp_path)
    times = [t for t, _ in server.asked]
    assert min(b - a for a, b in zip(times, times[1:])) >= 1 / 3 - 1e-9


def test_starting_again_skips_finished_pieces(tmp_path):
    run(tmp_path)
    assert run(tmp_path)[1].asked == []


def test_403_stops_at_once_and_can_be_resumed(tmp_path):
    with pytest.raises(dt.Stop, match="403"):
        run(tmp_path, {(0, 2): [403]})
    failed, server, _ = run(tmp_path)
    assert failed == 0 and len(server.asked) == 6


def test_a_404_is_reported_and_never_filled_in(tmp_path):
    assert run(tmp_path, {(1, 2): [404]})[0] == 1
    assert not (tmp_path / "1/2.jpg").exists() and dt.check([0, 1], tmp_path, 4) == 1


def test_ten_failures_in_a_row_stop_the_run(tmp_path):
    with pytest.raises(dt.Stop, match="in a row"):
        run(tmp_path, {(r, c): [404] for r in range(4) for c in range(4)}, range(4))


def test_no_internet_waits_without_using_up_retries(tmp_path):
    failed, server, _ = run(tmp_path, {(0, 1): ["offline"] * 200})
    assert failed == 0 and server.sleeps.count(dt.OFFLINE_WAIT) == 200 and len(server.asked) == 8


def test_no_internet_for_too_long_stops(tmp_path):
    with pytest.raises(dt.Stop, match="no internet"):
        run(tmp_path, {(0, 1): ["offline"] * 999})


def test_check_finds_damaged_missing_swapped_and_extra_files(tmp_path):
    run(tmp_path)
    a, b = tmp_path / "0/0.jpg", tmp_path / "1/1.jpg"
    first, second = a.read_bytes(), b.read_bytes()
    a.write_bytes(second), b.write_bytes(first)                   # swapped: 2 problems
    (tmp_path / "0/3.jpg").write_bytes(b"bad")                    # damaged: 1
    (tmp_path / "1/0.jpg").unlink()                               # missing: 1
    (tmp_path / "0/2 2.jpg").write_bytes(jpeg((0, 2)))            # a copy made by a sync: 1
    assert dt.check([0, 1], tmp_path, 4) == 5


def test_the_rest_and_the_strips_make_the_whole_band():
    assert sorted(dt.REST_ROWS + dt.STRIP_ROWS) == list(range(63, 193)) and len(dt.REST_ROWS) * dt.COLS == 61_952
