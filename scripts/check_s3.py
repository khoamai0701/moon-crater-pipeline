"""Are the tiles of the full run in S3, complete and undamaged? Run it before any worker starts.

    TILES_BUCKET=... python scripts/check_s3.py     # on the Mac, logged in to AWS

Only reads. Checks the names and the size of all 26,166 tiles, and the contents of 20 random ones.
It uses the aws command, because our Python packages can't use the "aws login" sign-in.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from cut_band import FULL
from enqueue_band import FOLDER, compare, expected_tiles

SAMPLE = 20


def sizes_in_s3(bucket: str) -> dict[str, int]:
    """{name: bytes} of everything in the folder. The aws command fetches all pages of the list."""
    answer = subprocess.run(["aws", "s3api", "list-objects-v2", "--bucket", bucket, "--prefix", f"{FOLDER}/",
                             "--query", "Contents[].[Key, Size]", "--output", "json"], check=True, stdout=subprocess.PIPE)
    return dict(json.loads(answer.stdout) or [])


def download(bucket: str, name: str, file: Path) -> None:
    subprocess.run(["aws", "s3", "cp", f"s3://{bucket}/{name}", str(file), "--only-show-errors"], check=True)


def main() -> None:
    bucket = os.environ.get("TILES_BUCKET")
    if not bucket:
        raise SystemExit("set TILES_BUCKET first")

    expected = {tile["image_path"] for tile in expected_tiles()}
    there = sizes_in_s3(bucket)
    compare(set(there), expected, "S3")

    here = {name: (FULL / Path(name).name).stat().st_size for name in expected}
    different = sorted(name for name in expected if there[name] != here[name])
    if different:
        raise SystemExit(f"{len(different)} tiles have another size in S3, such as {different[0]}")
    print(f"every size is the same: {sum(there.values())} bytes in S3, {sum(here.values())} on this Mac")

    with TemporaryDirectory() as folder:
        for name in random.sample(sorted(expected), SAMPLE):
            file = Path(folder) / Path(name).name
            download(bucket, name, file)
            if file.read_bytes() != (FULL / file.name).read_bytes():
                raise SystemExit(f"{name} is damaged in S3")
    print(f"{SAMPLE} random tiles downloaded, all identical\nPASS")


if __name__ == "__main__":
    main()
