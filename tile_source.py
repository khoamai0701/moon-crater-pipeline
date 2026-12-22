"""Read tiles from an S3 bucket. Used when TILES_BUCKET is set; otherwise tiles are local."""
from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Iterator, TypeVar

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, ConnectionError, HTTPClientError, IncompleteReadError

DOWNLOAD_TRIES = 3
PAUSE_SECONDS = 2  # between tries

T = TypeVar("T")


def s3_client():
    """An S3 client. On EC2 it gets temporary credentials from the machine's role."""
    # boto3 normally retries by itself. That is turned off so DOWNLOAD_TRIES is the real
    # number. With these timeouts, three tries stay well inside a tile's 5-minute lease.
    return boto3.client(
        "s3",
        config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=20),
    )


def is_temporary(error: Exception) -> bool:
    """True if trying again could help: network trouble, or S3 being busy or broken.

    A missing file or a refused permission gives the same answer every time.
    """
    if isinstance(error, ClientError):
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
        code = error.response.get("Error", {}).get("Code", "")
        return status >= 500 or status == 429 or code in ("SlowDown", "RequestTimeout")
    return isinstance(error, (ConnectionError, HTTPClientError, IncompleteReadError))


def with_retries(action: Callable[[], T]) -> T:
    """Run action() and return its result, trying up to DOWNLOAD_TRIES times."""
    for attempt in range(1, DOWNLOAD_TRIES + 1):
        try:
            return action()
        except Exception as error:
            if attempt == DOWNLOAD_TRIES or not is_temporary(error):
                raise error
            time.sleep(PAUSE_SECONDS)


def check_bucket(client, bucket: str) -> None:
    """Raise if the bucket is missing or this machine may not use it."""
    with_retries(lambda: client.head_bucket(Bucket=bucket))


@contextmanager
def s3_tile(client, bucket: str, key: str) -> Iterator[Path]:
    """The tile as a temporary local file, deleted when the with block ends."""
    data = with_retries(lambda: client.get_object(Bucket=bucket, Key=key)["Body"].read())
    with TemporaryDirectory() as folder:
        # Same bytes and same file name as the local tile, so detection sees no difference.
        file = Path(folder) / Path(key).name
        file.write_bytes(data)
        yield file
