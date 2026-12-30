"""Does claiming stay fast with 26,166 tiles in the queue? (docs/full_run_plan.md, part 5)

    docker compose up -d --wait db      # only the database, not the worker
    python scripts/long_list_test.py
    python scripts/long_list_test.py --without-indexes    # as it was before db/004_queue_indexes.sql

Makes its own temporary database and drops it at the end; the crater database is not used.
No model runs: a pause stands in for it. The limits were set before the first run.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import worker
from band_tiles import ROWS, tile_center, tiles_in_row

SERVER = "postgresql://crater:crater@127.0.0.1:5433"
WORKERS = 4
TILE_SECONDS = 0.243     # one tile on one AWS worker: 4 x 27.3 s / 450
PART = 240               # tiles timed at the start, the middle and the end
MAX_MEDIAN_MS = 10.0
MAX_P95_MS = 25.0


def fill(conn: psycopg.Connection) -> int:
    rows = []
    for row in range(ROWS):
        for col in range(tiles_in_row(row)):
            lon, lat = tile_center(row, col)
            rows.append((f"full_tiles/r{row:02d}_c{col:03d}.png", lat, lon % 360, 100))
    with conn.cursor() as cur, conn.transaction():
        # In batches: all 26,166 at once lost the connection in 20 of 36 tries through Docker on the Mac.
        for i in range(0, len(rows), 1000):
            cur.executemany("INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px) VALUES (%s, %s, %s, %s)", rows[i:i + 1000])
    return len(rows)


def example_results() -> list[Jsonb]:
    """Real detections of the strip tiles, so that the stored results have a real size."""
    tiles = json.loads((ROOT / "output" / "strip_test.json").read_text())
    return [Jsonb([{"xyxy": box, "confidence": c} for box, c in boxes]) for boxes in tiles.values()]


def work(url: str, name: str, turns: threading.Semaphore, pause: float, results: list[Jsonb], out: list, errors: list) -> None:
    """The worker's loop: expire, claim, (pretend to) detect, save."""
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            params = {"worker_id": name, "lease_seconds": worker.LEASE_SECONDS, "max_attempts": worker.MAX_ATTEMPTS}
            while turns.acquire(blocking=False):
                t0 = time.perf_counter()
                conn.execute(worker.EXPIRE_SQL, params)
                t1 = time.perf_counter()
                tile = conn.execute(worker.CLAIM_SQL, params).fetchone()
                t2 = time.perf_counter()
                if tile is None:
                    raise RuntimeError("nothing to claim, but tiles should be left")
                time.sleep(pause)
                t3 = time.perf_counter()
                saved = conn.execute(worker.DONE_SQL, {**params, "id": tile[0], "model_id": "fake", "result": results[tile[0] % len(results)]}).rowcount
                out.append((tile[0], (t1 - t0) * 1000, (t2 - t1) * 1000, (time.perf_counter() - t3) * 1000, saved))
    except Exception as error:
        errors.append(error)


def run(url: str, count: int, pause: float, results: list[Jsonb]) -> list[tuple]:
    turns, out, errors = threading.Semaphore(count), [], []
    threads = [threading.Thread(target=work, args=(url, f"w{i}", turns, pause, results, out, errors)) for i in range(WORKERS)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    if errors:
        raise errors[0]
    return out


def explain(conn: psycopg.Connection, sql: str) -> str:
    """What the database does for one question. Rolled back, so nothing is changed."""
    params = {"worker_id": "look", "lease_seconds": worker.LEASE_SECONDS, "max_attempts": worker.MAX_ATTEMPTS}
    with conn.transaction(force_rollback=True):
        lines = [r[0] for r in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)]
    return "\n".join("      " + line for line in lines)


def main(indexes: bool) -> int:
    name, results = f"long_list_test_{os.getpid()}", example_results()
    with psycopg.connect(f"{SERVER}/postgres", autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        try:
            return measure(f"{SERVER}/{name}", results, indexes)
        finally:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def measure(url: str, results: list[Jsonb], indexes: bool) -> int:
    failed, done = 0, []

    def line(ok: bool, text: str) -> None:
        nonlocal failed
        failed += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {text}", flush=True)

    with psycopg.connect(url, autocommit=True) as conn:
        for file in sorted((ROOT / "db").glob("*.sql"), key=lambda p: (p.name != "schema.sql", p.name)):
            if indexes or file.name != "004_queue_indexes.sql":
                conn.execute(file.read_text())
        total = fill(conn)
        print(f"{total} fake tiles, {WORKERS} workers, {'with' if indexes else 'WITHOUT'} the queue indexes")
        middle = total // 2 - PART // 2
        for where, before in (("start", 0), ("middle", middle), ("end", total - PART)):
            gap = before - len(done)
            if gap:
                started = time.perf_counter()
                fast = run(url, gap, 0, results)
                done += fast
                print(f"  (moved {gap} tiles down the list in {time.perf_counter() - started:.0f} s without pauses; "
                      f"median expire {np.median([d[1] for d in fast]):.2f}, claim {np.median([d[2] for d in fast]):.2f}, "
                      f"save {np.median([d[3] for d in fast]):.2f} ms)", flush=True)
            plan, expire_plan = explain(conn, worker.CLAIM_SQL), explain(conn, worker.EXPIRE_SQL)
            part = run(url, PART, TILE_SECONDS, results)
            done += part
            expire, claim, save = (np.array([p[i] for p in part]) for i in (1, 2, 3))
            both = expire + claim
            middle_ms, slow_ms = np.median(both), np.percentile(both, 95)
            print(f"{where.upper()}: tiles {before + 1} to {before + PART}")
            line(middle_ms <= MAX_MEDIAN_MS, f"both questions, median {middle_ms:.1f} ms (limit {MAX_MEDIAN_MS:.0f})")
            line(slow_ms <= MAX_P95_MS, f"both questions, 95th percentile {slow_ms:.1f} ms (limit {MAX_P95_MS:.0f}), slowest {both.max():.1f} ms")
            print(f"        median alone: expire {np.median(expire):.1f}, claim {np.median(claim):.1f}, save {np.median(save):.1f} ms")
            print("      one claim, explained by the database:\n" + plan)
            print("      one look for expired claims:\n" + expire_plan, flush=True)
        times = Counter(d[0] for d in done)
        status = dict(conn.execute("SELECT status, count(*) FROM tiles GROUP BY 1").fetchall())
        attempts = conn.execute("SELECT max(attempts) FROM tiles").fetchone()[0]
        line(status == {"done": total} and len(times) == total and max(times.values()) == 1 and attempts == 1 and all(d[4] == 1 for d in done),
             f"every tile claimed and saved exactly once: {status}, most claims of one tile {attempts}")
    print("RESULT:", "PASS" if not failed else f"FAIL, {failed} checks")
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--without-indexes"]):
        sys.exit(__doc__)
    sys.exit(main(indexes=not sys.argv[1:]))
