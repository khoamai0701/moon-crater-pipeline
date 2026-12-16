"""Worker: claim pending tiles one at a time, detect craters, save the result."""
from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

import psycopg
from huggingface_hub import hf_hub_download, snapshot_download
from psycopg.types.json import Jsonb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import detect

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
MODEL_REPO = "mvdelibas/ay-krater-lro-wac-yolo11s-v1"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")

CLAIM_SQL = """
    UPDATE tiles
    SET status = 'processing', claimed_by = %(worker_id)s, claimed_at = now(), attempts = attempts + 1
    WHERE id = (
        SELECT id
        FROM tiles
        WHERE status = 'pending'
        ORDER by created_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, image_path
"""

DONE_SQL = """
    UPDATE tiles
    SET status = 'done', result = %(result)s, last_error = NULL, finished_at = now()
    WHERE id = %(id)s
"""

FAILED_SQL = """
    UPDATE tiles
    SET status = 'failed', last_error = %(error)s, finished_at = now()
    WHERE id = %(id)s
"""


def find_craters(image_file: Path, weights_path: str) -> list[dict]:
    """Detections as plain dicts, ready to be stored as JSON."""
    return [
        {"xyxy": list(d.xyxy), "confidence": d.confidence}
        for d in detect(str(image_file), weights_path)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="stop after this many tiles")
    args = parser.parse_args()

    if not CLAIM_SQL.strip():
        raise SystemExit("CLAIM_SQL is empty: write it first")

    data_dir = Path(
        snapshot_download(DATASET_REPO, repo_type="dataset", allow_patterns=["images/test/*"])
    )
    weights_path = hf_hub_download(MODEL_REPO, "ay_krater_yolo11s.pt")
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    processed = 0

    # autocommit: each statement is saved as soon as it runs, so other workers
    # see a claim immediately and no lock is held while the model is working.
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        while args.limit is None or processed < args.limit:
            row = conn.execute(CLAIM_SQL, {"worker_id": worker_id}).fetchone()
            if row is None:
                break  # nothing left to claim

            tile_id, image_path = row
            try:
                craters = find_craters(data_dir / image_path, weights_path)
            except Exception as error:
                conn.execute(FAILED_SQL, {"id": tile_id, "error": repr(error)})
                print(f"{image_path}: failed: {error!r}", flush=True)
            else:
                conn.execute(DONE_SQL, {"id": tile_id, "result": Jsonb(craters)})
                print(f"{image_path}: {len(craters)} craters", flush=True)
            processed += 1

    print(f"{worker_id} finished, tiles processed: {processed}")


if __name__ == "__main__":
    main()
