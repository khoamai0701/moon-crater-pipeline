"""Worker: claim pending tiles one at a time, detect craters, save the result."""
from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Iterator

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from huggingface_hub import hf_hub_download, snapshot_download
from psycopg.types.json import Jsonb

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection import detect
from live_model import WeightsMismatch, fetch_weights, load_live_model, model_id
from tile_source import check_bucket, s3_client, s3_tile

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://crater:crater@127.0.0.1:5433/crater")
LOCAL_DATA_DIR = Path(__file__).resolve().parent.parent / "data"  # region tiles
TILES_BUCKET = os.environ.get("TILES_BUCKET")  # if set, every tile is read from this S3 bucket
LEASE_SECONDS = 300  # a claim older than this is treated as abandoned
MAX_ATTEMPTS = 3     # claims a tile gets before it is given up on
WAIT_SECONDS = 5     # pause between checks while other workers finish their tiles

# The live model, from model.json. MODEL_ID goes into every result this worker saves.
LIVE = load_live_model()
MODEL_ID = model_id(LIVE)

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
    SET status = 'done', result = %(result)s, model_id = %(model_id)s, last_error = NULL, finished_at = now()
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
    """The pinned model file, downloaded once and checked against the hash in model.json."""
    return fetch_weights(LIVE, download=hf_hub_download)


@contextmanager
def open_tile(image_path: str, source_image: str | None, s3) -> Iterator[Path]:
    """The tile's image as a local file, downloaded first if tiles are in S3."""
    if s3 is not None:
        with s3_tile(s3, TILES_BUCKET, image_path) as file:
            yield file
    else:
        # Region tiles are local files; the others are in the dataset download.
        root = LOCAL_DATA_DIR if source_image else dataset_dir()
        yield root / image_path


def find_craters(image_file: Path, weights: str) -> list[dict]:
    """Detections as plain dicts, ready to be stored as JSON."""
    return [
        {"xyxy": list(d.xyxy), "confidence": d.confidence}
        for d in detect(str(image_file), weights, imgsz=LIVE.imgsz, conf=LIVE.cutoff)
    ]


def should_quit(conn: psycopg.Connection) -> bool:
    """Called when there was nothing to claim: True if no tile can still need a worker."""
    # 'pending' counts too: a claim that is not committed yet still looks pending.
    count = conn.execute(
        "SELECT count(*) FROM tiles WHERE status IN ('pending', 'processing')"
    ).fetchone()[0]

    return count == 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, help="stop after this many tiles")
    args = parser.parse_args()

    if not CLAIM_SQL.strip():
        raise SystemExit("CLAIM_SQL is empty: write it first")
    if not EXPIRE_SQL.strip():
        raise SystemExit("EXPIRE_SQL is empty: write it first")

    # Check the model before claiming anything. A wrong file found later would fail every
    # tile and use up its attempts.
    try:
        weights = weights_path()
    except WeightsMismatch as error:
        raise SystemExit(f"refusing to start: {error}")

    # Same reason: without access to the bucket, every tile would fail.
    s3 = s3_client() if TILES_BUCKET else None
    if s3 is not None:
        try:
            check_bucket(s3, TILES_BUCKET)
        except (BotoCoreError, ClientError) as error:
            raise SystemExit(f"refusing to start: cannot use bucket {TILES_BUCKET}: {error}")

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
        waiting = False
        while args.limit is None or processed < args.limit:
            conn.execute(EXPIRE_SQL, params)
            row = conn.execute(CLAIM_SQL, params).fetchone()
            if row is None:
                if should_quit(conn):
                    break
                # Another worker still holds a tile. If it dies, its lease runs out and
                # the claim above picks the tile up.
                if not waiting:
                    print("nothing to claim, waiting for other workers to finish", flush=True)
                    waiting = True
                time.sleep(WAIT_SECONDS)
                continue
            waiting = False

            tile_id, image_path, source_image = row
            try:
                with open_tile(image_path, source_image, s3) as image_file:
                    craters = find_craters(image_file, weights)
            except Exception as error:
                sql, values = FAILED_SQL, {"error": repr(error)}
                message = f"failed: {error!r}"
            else:
                sql, values = DONE_SQL, {"result": Jsonb(craters), "model_id": MODEL_ID}
                message = f"{len(craters)} craters"
            saved = conn.execute(sql, {**params, **values, "id": tile_id}).rowcount
            if not saved:
                message = "claim lost to another worker, result discarded"
            print(f"{image_path}: {message}", flush=True)
            processed += 1

    print(f"{worker_id} finished, tiles processed: {processed}")


if __name__ == "__main__":
    main()
