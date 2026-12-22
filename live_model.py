"""Which model is live. model.json is the one place that says so."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

MODEL_JSON = Path(__file__).resolve().parent / "model.json"


class WeightsMismatch(Exception):
    """The weights file is not the one model.json names."""


@dataclass(frozen=True)
class LiveModel:
    repo: str
    filename: str
    revision: str   # the Hugging Face commit the file is downloaded from
    sha256: str     # hash of the weights file itself
    imgsz: int
    cutoff: float
    val: dict       # val scores recorded when this model was chosen


def load_live_model(path: Path = MODEL_JSON) -> LiveModel:
    """Read model.json and refuse anything malformed, so a typo fails here and not in a worker."""
    raw = json.loads(Path(path).read_text())
    try:
        source = raw["source"]
        live = LiveModel(
            repo=source["repo"],
            filename=source["file"],
            revision=source["revision"],
            sha256=raw["sha256"],
            imgsz=raw["imgsz"],
            cutoff=raw["cutoff"],
            val=raw["val"],
        )
    except KeyError as missing:
        raise ValueError(f"{path}: missing field {missing}") from None

    if not re.fullmatch(r"[0-9a-f]{40}", live.revision):
        raise ValueError(f"{path}: revision must be a full 40-character commit hash")
    if not re.fullmatch(r"[0-9a-f]{64}", live.sha256):
        raise ValueError(f"{path}: sha256 must be 64 lowercase hex characters")
    if isinstance(live.imgsz, bool) or not isinstance(live.imgsz, int) or live.imgsz <= 0 or live.imgsz % 32:
        raise ValueError(f"{path}: imgsz must be a positive multiple of 32")
    if isinstance(live.cutoff, bool) or not isinstance(live.cutoff, (int, float)) or not 0 < live.cutoff < 1:
        raise ValueError(f"{path}: cutoff must be a number between 0 and 1")
    for field in ("f1", "precision", "recall", "detections_per_label", "min_size_px", "measured"):
        if field not in live.val:
            raise ValueError(f"{path}: val is missing {field!r}")
    return live


def model_id(live: LiveModel) -> str:
    """A short label for results: weights hash, image size and cutoff all appear in it.

    Changing any one of the three gives a different id, because each changes what the
    tile's craters would be.
    """
    return f"{live.sha256[:12]}-i{live.imgsz}-c{live.cutoff:g}"


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_weights(live: LiveModel, download: Callable[..., str] | None = None) -> str:
    """Download the pinned file and check its hash. Raises WeightsMismatch if it differs."""
    if download is None:
        from huggingface_hub import hf_hub_download as download
    path = download(live.repo, live.filename, revision=live.revision)
    actual = file_sha256(path)
    if actual != live.sha256:
        raise WeightsMismatch(
            f"{path}: sha256 is {actual[:12]}..., model.json expects {live.sha256[:12]}..."
        )
    return path
