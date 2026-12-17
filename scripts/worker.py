"""Worker: claim pending tiles one at a time, detect craters, save the result."""
from __future__ import annotations

import argparse
import os
import socket
import sys
from functools import lru_cache
from pathlib import Path

import psycopg
from huggingface_hub import hf_hub_download, snapshot_download
from psycopg.types.json import Jsonb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import detect

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
MODEL_REPO = "mvdelibas/ay-krater-lro-wac-yolo11s-v1"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")
LOCAL_DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # region tiles
LEASE_SECONDS = 300  # a claim older than this is treated as abandoned
MAX_ATTEMPTS = 3     # claims a tile gets before it is given up on

CLAIM_SQL = """
    UPDATE tiles
    SET status = 'processing', claimed_by = %(worker_id)s, claimed_at = now(), attempts = attempts + 1
    WHERE id = (
        SELECT id
        FROM tiles
        WHERE status = 'pending'
            OR (status = 'processing' AND claimed_at < now() - make_interval(secs => %(lease_seconds)s) AND attempts < %(max_attempts)s)
        ORDER by created_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, image_path, source_image
"""

EXPIRE_SQL = """
    UPDATE tiles
    SET status = 'failed', last_error = 'lease expired: no attempts left', finished_at = now()
    WHERE status = 'processing' AND claimed_at < now() - make_interval(secs => %(lease_seconds)s) AND attempts >= %(max_attempts)s
"""

DONE_SQL = """
    UPDATE tiles
    SET status = 'done', result = %(result)s, last_error = NULL, finished_at = now()
    WHERE id = %(id)s AND claimed_by = %(worker_id)s
"""

FAILED_SQL = """
    UPDATE tiles
    SET status = 'failed', last_error = %(error)s, finished_at = now()
    WHERE id = %(id)s AND claimed_by = %(worker_id)s
"""


@lru_cache(maxsize=1)
def dataset_dir() -> Path:
    """The dataset's test images, downloaded the first time a tile needs them."""
    return Path(
        snapshot_download(DATASET_REPO, repo_type="dataset", allow_patterns=["images/test/*"])
    )


@lru_cache(maxsize=1)
def weights_path() -> str:
    """The model file, downloaded the first time a tile needs it."""
    return hf_hub_download(MODEL_REPO, "ay_krater_yolo11s.pt")


def find_craters(image_file: Path, weights: str) -> list[dict]:
    """Detections as plain dicts, ready to be stored as JSON."""
    return [
        {"xyxy": list(d.xyxy), "confidence": d.confidence}
        for d in detect(str(image_file), weights)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="stop after this many tiles")
    args = parser.parse_args()

    if not CLAIM_SQL.strip():
        raise SystemExit("CLAIM_SQL is empty: write it first")
    if not EXPIRE_SQL.strip():
        raise SystemExit("EXPIRE_SQL is empty: write it first")

    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    processed = 0

    # autocommit: each statement is saved as soon as it runs, so other workers
    # see a claim immediately and no lock is held while the model is working.
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        params = {
            "worker_id": worker_id,
            "lease_seconds": LEASE_SECONDS,
            "max_attempts": MAX_ATTEMPTS,
        }
        while args.limit is None or processed < args.limit:
            conn.execute(EXPIRE_SQL, params)
            row = conn.execute(CLAIM_SQL, params).fetchone()
            if row is None:
                break  # nothing left to claim

            tile_id, image_path, source_image = row
            # Region tiles are local files; the others are in the dataset download.
            root = LOCAL_DATA_DIR if source_image else dataset_dir()
            try:
                craters = find_craters(root / image_path, weights_path())
            except Exception as error:
                sql, values = FAILED_SQL, {"error": repr(error)}
                message = f"failed: {error!r}"
            else:
                sql, values = DONE_SQL, {"result": Jsonb(craters)}
                message = f"{len(craters)} craters"
            saved = conn.execute(sql, {**params, **values, "id": tile_id}).rowcount
            if not saved:
                message = "claim lost to another worker, result discarded"
            print(f"{image_path}: {message}", flush=True)
            processed += 1

    print(f"{worker_id} finished, tiles processed: {processed}")


if __name__ == "__main__":
    main()
