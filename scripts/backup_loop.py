"""Back up the database to S3 every 5 minutes, until every tile is finished.

    TILES_BUCKET=... python3 scripts/backup_loop.py     # on the database machine; Ctrl-C stops it

Start it after the queue is filled. A backup that fails prints a loud error, and the next one still runs.
Only standard Python: the database machine does not have our packages.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

CONTAINER = "db"
DATABASE = "crater"
FOLDER = Path.home() / "backups"
EVERY = 300    # seconds between backups
TIMEOUT = 240  # a command stuck for this long counts as failed

FINISHED_SQL = "SELECT count(*) > 0 AND count(*) FILTER (WHERE status IN ('pending', 'processing')) = 0 FROM tiles"


def in_database(*command: str, stdout) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", CONTAINER, *command], check=True, timeout=TIMEOUT, stdout=stdout)


def run_finished() -> bool:
    """True if there are tiles and none is waiting or in progress."""
    answer = in_database("psql", "-U", "crater", "-d", DATABASE, "-tAc", FINISHED_SQL, stdout=subprocess.PIPE)
    return answer.stdout.strip() == b"t"


def dump(file: Path) -> None:
    with open(file, "wb") as out:
        in_database("pg_dump", "-U", "crater", "-Fc", DATABASE, stdout=out)


def upload(file: Path) -> None:
    target = f"s3://{os.environ['TILES_BUCKET']}/backups/{file.name}"
    subprocess.run(["aws", "s3", "cp", str(file), target, "--only-show-errors"], check=True, timeout=TIMEOUT)


def back_up() -> None:
    """Dump, upload, delete. An error in one step skips the steps after it."""
    FOLDER.mkdir(exist_ok=True)
    unfinished = FOLDER / "unfinished.part"
    dump(unfinished)
    file = unfinished.rename(FOLDER / time.strftime("%Y-%m-%d_%H-%M-%S.dump", time.gmtime()))
    upload(file)
    file.unlink()
    print(f"backup uploaded: {file.name}", flush=True)


def main() -> None:
    if not os.environ.get("TILES_BUCKET"):
        raise SystemExit("set TILES_BUCKET first")
    while True:
        try:
            last = run_finished()  # asked before the backup, so the last backup holds every result
            back_up()
            if last:
                print("every tile is finished and backed up", flush=True)
                return
        except Exception as error:
            print(f"\n{'!' * 60}\nBACKUP FAILED: {error}\nNext try in {EVERY} seconds.\n{'!' * 60}\n", file=sys.stderr, flush=True)
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
