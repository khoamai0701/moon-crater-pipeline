"""Can a run continue from a backup after its database is lost? (docs/full_run_plan.md, part 5)

    docker compose up -d --wait db      # only the database, not the worker
    python scripts/restore_test.py      # 5 to 10 minutes: it waits out the real lease

The real worker, model and 64 region tiles, in temporary databases that are dropped at the end.
The crater database is not used. What counts as a pass was written down before the first run.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import worker
from merging import to_region_box

SERVER = "postgresql://crater:crater@127.0.0.1:5433"
WORKERS = 2
TILES = 64
REGION_SIZE = 2880
KNOWN_MERGED = 632
SQL_FILES = ("schema.sql", "002_add_offsets.sql", "003_add_model_id.sql", "004_queue_indexes.sql")
TILE_SQL = "SELECT image_path, status, attempts, claimed_by, claimed_at, finished_at, result, model_id, x_offset, y_offset FROM tiles"


@contextmanager
def temporary_database(label: str, schema: bool = True):
    name = f"restore_test_{label}_{os.getpid()}"
    with psycopg.connect(f"{SERVER}/postgres", autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        try:
            if schema:
                with psycopg.connect(f"{SERVER}/{name}", autocommit=True) as conn:
                    for file in SQL_FILES:
                        conn.execute((ROOT / "db" / file).read_text())
            yield name
        finally:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def environment(name: str) -> dict:
    env = {**os.environ, "DATABASE_URL": f"{SERVER}/{name}"}
    env.pop("TILES_BUCKET", None)  # local tiles only
    return env


def fill(name: str) -> None:
    subprocess.run([sys.executable, ROOT / "scripts" / "enqueue_region.py"], env=environment(name), check=True)


def start_workers(name: str, log) -> list[subprocess.Popen]:
    return [subprocess.Popen([sys.executable, ROOT / "scripts" / "worker.py"], env=environment(name), cwd=ROOT,
                             stdout=log, stderr=subprocess.STDOUT) for _ in range(WORKERS)]


def read(name: str) -> dict[str, dict]:
    with psycopg.connect(f"{SERVER}/{name}") as conn:
        cur = conn.execute(TILE_SQL)
        columns = [c.name for c in cur.description]
        return {row[0]: dict(zip(columns, row)) for row in cur}


def done_count(name: str) -> int:
    return sum(t["status"] == "done" for t in read(name).values())


def wait_until_done(name: str, wanted: int, workers: list[subprocess.Popen]) -> None:
    while done_count(name) < wanted:
        if any(w.poll() is not None for w in workers):
            raise SystemExit("a worker stopped too early")
        time.sleep(0.05)


def finish(workers: list[subprocess.Popen], limit: float) -> list[int]:
    end = time.monotonic() + limit
    try:
        return [w.wait(max(1, end - time.monotonic())) for w in workers]
    finally:
        for w in workers:
            w.kill()


def in_container(*command: str, **kwargs) -> None:
    subprocess.run(["docker", "compose", "exec", "-T", "db", *command], cwd=ROOT, check=True, **kwargs)


def merged(tiles: dict[str, dict]) -> list:
    found = []
    for t in tiles.values():
        for crater in t["result"]:
            box = to_region_box(crater["xyxy"], t["x_offset"], t["y_offset"], REGION_SIZE)
            if box is not None:
                found.append((*box, crater["confidence"]))
    return sorted(found)


def main() -> int:
    failed = 0

    def line(ok: bool, text: str) -> None:
        nonlocal failed
        failed += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {text}", flush=True)

    with tempfile.TemporaryDirectory() as folder, open(Path(folder) / "workers.log", "w+") as log:
        backup = Path(folder) / "backup.dump"

        print("1. The run nobody interrupts (the answer key)", flush=True)
        with temporary_database("key") as name:
            fill(name)
            print("   workers ended with", finish(start_workers(name, log), 300))
            key = read(name)
        assert len(key) == TILES and all(t["status"] == "done" for t in key.values()), "the answer key is not complete"
        print(f"   {TILES} tiles, merged {len(merged(key))}", flush=True)

        print("2. The run that loses its database", flush=True)
        with temporary_database("lost") as name:
            fill(name)
            workers = start_workers(name, log)
            try:
                wait_until_done(name, TILES // 2, workers)
                with open(backup, "wb") as file:
                    in_container("pg_dump", "-U", "crater", "-Fc", name, stdout=file)
                after_backup = done_count(name)
                wait_until_done(name, after_backup + 8, workers)
            finally:
                for w in workers:
                    w.kill()  # no chance to clean up
                    w.wait()
            lost_at = done_count(name)
        print(f"   backup {backup.stat().st_size} bytes; {lost_at} tiles were done when the workers and the database were lost", flush=True)

        print("3. A new database from the backup, and new workers", flush=True)
        with temporary_database("new", schema=False) as name:
            with open(backup, "rb") as file:
                in_container("pg_restore", "-U", "crater", "--exit-on-error", "-d", name, stdin=file)
            saved = read(name)
            groups = {s: {p for p, t in saved.items() if t["status"] == s} for s in ("done", "processing", "pending")}
            print("   in the backup:", {s: len(p) for s, p in groups.items()}, flush=True)
            with psycopg.connect(f"{SERVER}/{name}") as conn:
                indexes = {r[0] for r in conn.execute("SELECT indexname FROM pg_indexes WHERE tablename = 'tiles'")}
            started = time.monotonic()
            codes = finish(start_workers(name, log), worker.LEASE_SECONDS + 300)
            took = time.monotonic() - started
            new = read(name)
        log.seek(0)
        discarded = log.read().count("claim lost")

    print(f"RESULTS (the new workers took {took:.0f} s and ended with {codes})")
    status = {s: sum(t["status"] == s for t in new.values()) for s in ("done", "failed", "processing", "pending")}
    line(len(new) == TILES and status["done"] == TILES and codes == [0] * WORKERS, f"all tiles finished, none failed: {status}")
    same = sum(new[p]["result"] == key[p]["result"] and new[p]["model_id"] == key[p]["model_id"] for p in key if p in new)
    line(same == TILES, f"tiles with exactly the answer key's detections: {same} of {TILES}")
    a, b = merged(key), merged(new)
    line(a == b and len(b) == KNOWN_MERGED, f"merged detections: {len(b)}, answer key {len(a)}, known {KNOWN_MERGED}")
    untouched = sum(new[p] == saved[p] for p in groups["done"])
    line(untouched == len(groups["done"]), f"tiles done in the backup and not touched again: {untouched} of {len(groups['done'])}")
    line(len(groups["processing"]) >= 1, f"tiles in progress in the backup: {len(groups['processing'])} (0 would mean: not tested, repeat the run)")
    for p in sorted(groups["processing"]):
        old, now = saved[p], new[p]
        waited = (now["claimed_at"] - old["claimed_at"]).total_seconds()
        line(now["status"] == "done" and now["attempts"] == old["attempts"] + 1 == 2 and now["claimed_by"] != old["claimed_by"] and waited >= worker.LEASE_SECONDS,
             f"{Path(p).name}: taken over {waited:.1f} s after its first claim, attempts {now['attempts']}, {now['status']}")
    line(all(new[p]["attempts"] == 1 for p in groups["pending"]), f"waiting tiles done on their first try: {sum(new[p]['attempts'] == 1 for p in groups['pending'])} of {len(groups['pending'])}")
    line({"tiles_open", "tiles_claimed"} <= indexes, f"indexes in the restored database: {sorted(indexes)}")
    print(f"  results discarded because a claim was lost: {discarded}")
    print("RESULT:", "PASS" if not failed else f"FAIL, {failed} checks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
