"""Check crash recovery against the stuck tile. Everything is rolled back."""
import psycopg
from psycopg.types.json import Jsonb

import worker

OLD, NEW = "dead-worker", "new-worker"


def main() -> None:
    with psycopg.connect(worker.DATABASE_URL) as conn:
        row = conn.execute("SELECT id FROM tiles WHERE status = 'processing' ORDER BY id").fetchone()
        if row is None:
            raise SystemExit("no stuck tile: interrupt a worker with Ctrl+C first")
        stuck = row[0]
        params = {
            "id": stuck,
            "worker_id": NEW,
            "lease_seconds": worker.LEASE_SECONDS,
            "max_attempts": worker.MAX_ATTEMPTS,
            "result": Jsonb([]),
            "error": "test",
        }

        def abandon(age_seconds: int, attempts: int) -> None:
            conn.execute(
                "UPDATE tiles SET status = 'processing', claimed_by = %s, attempts = %s,"
                " claimed_at = now() - make_interval(secs => %s) WHERE id = %s",
                [OLD, attempts, age_seconds, stuck],
            )

        def claim():
            found = conn.execute(worker.CLAIM_SQL, params).fetchone()
            return found and found[0]

        def status() -> str:
            return conn.execute("SELECT status FROM tiles WHERE id = %s", [stuck]).fetchone()[0]

        def check(number: int, label: str, ok: bool) -> None:
            print(f"{'PASS' if ok else 'FAIL'}  TODO {number}: {label}")

        expired = worker.LEASE_SECONDS + 60

        # force_rollback undoes every change made inside this block.
        with conn.transaction(force_rollback=True):
            # Set the other unfinished tiles aside so only the stuck one can be claimed.
            conn.execute(
                "UPDATE tiles SET status = 'failed'"
                " WHERE status IN ('pending', 'processing') AND id <> %s",
                [stuck],
            )

            abandon(0, 1)
            check(1, "a fresh lease is left alone", claim() is None)

            abandon(expired, 1)
            check(1, "an expired lease is claimed again", claim() == stuck)

            late = {**params, "worker_id": OLD}
            check(3, "the old worker cannot mark it done", conn.execute(worker.DONE_SQL, late).rowcount == 0)
            check(3, "the old worker cannot mark it failed", conn.execute(worker.FAILED_SQL, late).rowcount == 0)
            check(3, "the new worker can mark it done", conn.execute(worker.DONE_SQL, params).rowcount == 1)

            abandon(0, worker.MAX_ATTEMPTS)
            conn.execute(worker.EXPIRE_SQL, params)
            check(2, "a last attempt still running is left alone", status() == "processing")

            abandon(expired, worker.MAX_ATTEMPTS)
            check(1, "a tile out of attempts is not claimed", claim() is None)

            abandon(expired, worker.MAX_ATTEMPTS)
            conn.execute(worker.EXPIRE_SQL, params)
            check(2, "a tile out of attempts becomes failed", status() == "failed")


if __name__ == "__main__":
    main()
