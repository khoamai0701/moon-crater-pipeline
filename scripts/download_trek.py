"""Download NASA Trek map pieces politely (docs/full_run_plan.md, "Trek download plan").

    python scripts/download_trek.py strips   # only the 45 degree test strips; run again to resume
    python scripts/download_trek.py check    # read the strips from disk again: nothing missing or broken
    python scripts/download_trek.py rest     # everything between the strips; run again to resume
    python scripts/download_trek.py check-all    # check the whole band, and rebuild the known region from it

One connection, at most 3 requests per second. A piece gets its final name only after it
has been checked, so a file with its final name is always complete.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import json
import math
import socket
import ssl
import sys
import time
from pathlib import Path

import certifi
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from map_data import MAP_DATA

HOST = "trek.nasa.gov"
PATH = "/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/8/{row}/{col}.jpg"
USER_AGENT = "moon-crater-pipeline/1.0 (one connection, max 3 requests per second)"
BAND_ROWS = [*range(63, 193)]
STRIP_ROWS = [*range(63, 68), *range(189, 193)]
REST_ROWS = [row for row in BAND_ROWS if row not in STRIP_ROWS]
COLS = 512
SIDE = 256
PER_SECOND = 3.0
RETRY_WAITS = [5, 30, 120]
BUSY_WAIT = 300
MAX_BUSY = 5
MAX_FAILED_IN_A_ROW = 10
OFFLINE_WAIT = 60
MAX_OFFLINE = 240  # waits, so 4 hours
OUT = MAP_DATA / "trek" / "z8"


class Stop(Exception):
    """End the whole run now. Everything saved so far is kept."""


class Broken(Exception):
    """This answer can't be used. Trying again may help."""


def check_image(data: bytes) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            if (image.format, image.size, image.mode) != ("JPEG", (SIDE, SIDE), "L"):
                raise Broken(f"unexpected image: {image.format} {image.size} {image.mode}")
            return np.asarray(image)
    except (OSError, SyntaxError) as error:
        raise Broken(f"does not decode: {error}") from error


def load_manifest(out: Path) -> dict[str, dict]:
    """The last record of each piece. A line cut off by a crash is ignored."""
    records = {}
    path = out / "manifest.jsonl"
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            record = json.loads(line)
            records[record["piece"]] = record
        except (ValueError, KeyError):
            continue
    return records


class Offline(Exception):
    """The server's name can't be looked up, so this Mac has no internet. Nothing was sent to the server."""


class Downloader:
    def __init__(self, connect=None, sleep=time.sleep, clock=time.monotonic):
        tls = ssl.create_default_context(cafile=certifi.where())
        self.connect = connect or (lambda: http.client.HTTPSConnection(HOST, timeout=30, context=tls))
        self.sleep, self.clock = sleep, clock
        self.connection, self.gap, self.last = None, 1 / PER_SECOND, float("-inf")

    def ask(self, row: int, col: int) -> tuple[int, bytes, str | None]:
        self.sleep(max(0.0, self.last + self.gap - self.clock()))
        self.last = self.clock()
        try:
            self.connection = self.connection or self.connect()
            self.connection.request("GET", PATH.format(row=row, col=col), headers={"User-Agent": USER_AGENT})
            response = self.connection.getresponse()
            data = response.read()  # raises IncompleteRead if shorter than announced
            return response.status, data, response.getheader("Retry-After")
        except (OSError, http.client.HTTPException) as error:
            if self.connection:
                self.connection.close()
            self.connection = None
            if isinstance(error, socket.gaierror):
                raise Offline from error
            raise Broken(f"connection: {error!r}") from error

    def piece(self, row: int, col: int) -> bytes | None:
        """The checked bytes, or None if the server says the piece does not exist."""
        waits, busy, offline = list(RETRY_WAITS), 0, 0
        while True:
            try:
                status, data, retry_after = self.ask(row, col)
                if status == 200:
                    check_image(data)
                    return data
                if status == 404:
                    return None
                if status == 403:
                    raise Stop("the server answered 403, not allowed")
                if status in (429, 503):
                    busy += 1
                    if busy > MAX_BUSY:
                        raise Stop("the server keeps saying it is busy")
                    wait = int(retry_after) if (retry_after or "").isdigit() else BUSY_WAIT
                    self.gap *= 2
                    print(f"{row}/{col}: status {status}, waiting {wait} s, then half speed", flush=True)
                    self.sleep(wait)
                    continue
                raise Broken(f"status {status}")
            except Offline:
                offline += 1
                if offline == 1:
                    print(f"{row}/{col}: no internet, waiting for it", flush=True)
                if offline > MAX_OFFLINE:
                    raise Stop("no internet for a long time")
                self.sleep(OFFLINE_WAIT)
            except Broken as error:
                if not waits:
                    raise
                print(f"{row}/{col}: {error}, trying again in {waits[0]} s", flush=True)
                self.sleep(waits.pop(0))


def download(rows: list[int], out: Path = OUT, downloader: Downloader | None = None, cols: int = COLS) -> int:
    downloader = downloader or Downloader()
    out.mkdir(parents=True, exist_ok=True)
    known = load_manifest(out)
    pieces = [(r, c) for r in rows for c in range(cols)]
    todo = [(r, c) for r, c in pieces if f"{r}/{c}" not in known or not (out / f"{r}/{c}.jpg").exists()]
    print(f"{len(pieces)} pieces, {len(pieces) - len(todo)} already here, {len(todo)} to get", flush=True)
    failed, in_a_row, started = [], 0, time.monotonic()
    with open(out / "manifest.jsonl", "a") as manifest:
        if manifest.tell():
            manifest.write("\n")  # ends a line that a crash may have cut off
        for number, (row, col) in enumerate(todo, start=1):
            try:
                data = downloader.piece(row, col)
                problem = "missing on the server (404)" if data is None else None
            except Broken as error:
                data, problem = None, str(error)
            if problem:
                failed.append(f"{row}/{col}")
                in_a_row += 1
                print(f"FAILED {row}/{col}: {problem}", flush=True)
                if in_a_row >= MAX_FAILED_IN_A_ROW:
                    raise Stop(f"{in_a_row} pieces failed in a row")
                continue
            in_a_row = 0
            final = out / f"{row}/{col}.jpg"
            final.parent.mkdir(exist_ok=True)
            partial = final.with_suffix(".part")
            partial.write_bytes(data)
            record = {"piece": f"{row}/{col}", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            manifest.write(json.dumps(record) + "\n")
            manifest.flush()
            partial.rename(final)
            if number % 500 == 0:
                print(f"{number}/{len(todo)} after {(time.monotonic() - started) / 60:.1f} min", flush=True)
    print(f"downloaded {len(todo) - len(failed)}, failed {len(failed)}: {failed[:20]}", flush=True)
    return len(failed)


def check(rows: list[int], out: Path = OUT, cols: int = COLS) -> int:
    """Read every piece from disk again. Returns the number of missing, extra or broken pieces."""
    known = load_manifest(out)
    expected = {f"{r}/{c}" for r in rows for c in range(cols)}
    allowed = expected | {f"{r}/{c}" for r in BAND_ROWS for c in range(COLS)}
    present = {f"{p.parent.name}/{p.stem}" for p in out.glob("*/*.jpg")}
    missing, extra, broken = sorted(expected - present), sorted(present - allowed), []
    leftovers = list(out.glob("*/*.part"))
    flat, hashes, edges, above = [], {}, [], (None, {})
    for row in sorted(rows):  # one row in memory at a time, and the row above it
        images = {}
        for col in range(cols):
            piece = f"{row}/{col}"
            if piece not in present:
                continue
            data = (out / f"{piece}.jpg").read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            try:
                if known.get(piece, {}).get("sha256") != digest:
                    raise Broken("does not match the sha256 in the manifest")
                images[col] = image = check_image(data).astype(np.float32)
            except Broken as error:
                broken.append(f"{piece}: {error}")
                continue
            if image.min() == image.max():
                flat.append(piece)
            hashes.setdefault(digest, []).append(piece)
        # Across a shared edge, brightness should change about as little as just inside a piece.
        for col, a in images.items():
            right, over = images.get((col + 1) % cols), above[1].get(col) if above[0] == row - 1 else None
            if right is not None:
                edges.append((np.abs(a[:, -1] - right[:, 0]).mean(), np.abs(a[:, -1] - a[:, -2]).mean(), f"{row}/{col} right"))
            if over is not None:
                edges.append((np.abs(over[-1] - a[0]).mean(), np.abs(over[-1] - over[-2]).mean(), f"{row - 1}/{col} below"))
        above = (row, images)
    same = [group for group in hashes.values() if len(group) > 1]

    print(f"expected {len(expected)}, present {len(present & expected)}")
    print(f"missing {len(missing)} {missing[:10]}, extra {len(extra)} {extra[:10]}, "
          f"broken {len(broken)} {broken[:10]}, unfinished files {len(leftovers)}")
    print(f"to look at: single-color {len(flat)} {flat[:10]}, identical groups {len(same)} {same[:5]}")
    if edges:
        across, inside = np.array([e[0] for e in edges]), np.array([e[1] for e in edges])
        print(f"edges: {len(edges)}, median change across {np.median(across):.2f}, just inside {np.median(inside):.2f}")
        for jump, usual, where in sorted(edges, key=lambda e: e[0] - e[1], reverse=True)[:8]:
            print(f"  worst: {where}: across {jump:.1f}, inside {usual:.1f}")
    problems = len(missing) + len(extra) + len(broken) + len(leftovers)
    print("CHECK", "PASS: nothing missing or broken" if not problems else f"FAIL: {problems} problems")
    return problems


def rebuild_region(out: Path = OUT) -> bool:
    """Build region_0N_295E again from the pieces, exactly like download_region.py, and compare every pixel."""
    from download_region import CENTER_LAT, CENTER_LON_E, M_PER_PX, MOON_RADIUS_M, NAME, SIZE, WORLD_WIDTH

    half = SIZE * M_PER_PX / (2 * math.pi * MOON_RADIUS_M / WORLD_WIDTH) / 2
    x = ((CENTER_LON_E + 180) % 360) * WORLD_WIDTH / 360
    y = (90 - CENTER_LAT) * WORLD_WIDTH / 360
    cols = range(int((x - half) // SIDE), int((x + half) // SIDE) + 1)
    rows = range(int((y - half) // SIDE), int((y + half) // SIDE) + 1)
    mosaic = Image.new("L", (len(cols) * SIDE, len(rows) * SIDE))
    for j, row in enumerate(rows):
        for i, col in enumerate(cols):
            mosaic.paste(Image.fromarray(check_image((out / f"{row}/{col}.jpg").read_bytes())), (i * SIDE, j * SIDE))
    x0, y0 = cols.start * SIDE, rows.start * SIDE
    box = (x - half - x0, y - half - y0, x + half - x0, y + half - y0)
    region = np.asarray(mosaic.resize((SIZE, SIZE), Image.Resampling.LANCZOS, box=box))
    saved = np.asarray(Image.open(Path(__file__).resolve().parent.parent / "data" / "regions" / f"{NAME}.png"))
    same = np.array_equal(region, saved)
    print("REGION", "PASS: rebuilt pixel for pixel" if same else f"FAIL: {(region != saved).sum()} pixels differ")
    return same


if __name__ == "__main__":
    command = sys.argv[1:]
    try:
        if command == ["strips"]:
            sys.exit(1 if download(STRIP_ROWS) else 0)
        elif command == ["check"]:
            sys.exit(1 if check(STRIP_ROWS) else 0)
        elif command == ["rest"]:
            sys.exit(1 if download(REST_ROWS) else 0)
        elif command == ["check-all"]:
            problems = check(BAND_ROWS)
            sys.exit(0 if rebuild_region() and not problems else 1)
        sys.exit(__doc__)
    except Stop as reason:
        sys.exit(f"STOPPED: {reason}. Run it again later to resume.")
