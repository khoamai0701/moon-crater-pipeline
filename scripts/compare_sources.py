"""Compare the USGS mosaic with NASA Trek on region_0N_295E (docs/full_run_plan.md, part 2, checks 1 to 3).

    python scripts/compare_sources.py fetch     # download only the region's rows (0.32 GB)
    python scripts/compare_sources.py detect trek|shifted|usgs
    python scripts/compare_sources.py report    # the three checks; exit 1 if any fails

The limits below were committed before any result was seen. Do not tune them.
"""
from __future__ import annotations

import json
import math
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import certifi
import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from cut_tiles import TILE, offsets
from map_data import MAP_DATA
from merging import to_region_box
from size_floor import passes_size_floor

MAX_SHIFT_PX = 1.0
COUNT_RANGE = (600, 664)
MAX_SHARE_DROP = 5.0
KNOWN_TREK_COUNT = 632
IOU = 0.5

URL = "https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/Lunar_LRO_LROC-WAC_Mosaic_global_100m_June2013.tif"
ETAG = '"47d026c2618ee60e92eda4f2e0e5347b-711"'  # the file version whose header was read
MAP_WIDTH = 109164           # pixels per row, one byte each
FIRST_ROW_BYTE = 874303      # rows follow each other without gaps
LEFT_M, TOP_M = -5458203.0763469, 2729101.53817345
RADIUS_M = 1_737_400
M_PER_PX = 100.0

NAME = "region_0N_295E"
SIZE = 2880
MARGIN = 8                   # extra rows and columns for the resize filter
DATA, WORK = MAP_DATA / "usgs", ROOT / "output" / "compare_sources"
REGION_FILES = {
    "trek": ROOT / "data" / "regions" / f"{NAME}.png",
    "shifted": DATA / f"{NAME}_trek_shifted.png",
    "usgs": DATA / f"{NAME}_usgs.png",
}


def region_corner() -> tuple[float, float]:
    """Left and top edge of the region in USGS pixels (fractions allowed)."""
    info = json.loads((ROOT / "data" / "regions" / f"{NAME}.json").read_text())
    lon = (info["center_lon"] + 180) % 360 - 180
    center_x = (math.radians(lon) * RADIUS_M - LEFT_M) / M_PER_PX
    center_y = (TOP_M - math.radians(info["center_lat"]) * RADIUS_M) / M_PER_PX
    half = info["size"] * info["m_per_px"] / M_PER_PX / 2
    return center_x - half, center_y - half


def fetch() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tls = ssl.create_default_context(cafile=certifi.where())
    left, top = region_corner()
    first, last = int(top) - MARGIN, int(top) + SIZE + MARGIN  # last is not included

    def rows(start: int) -> np.ndarray:
        stop = min(start + 100, last)
        a, b = (FIRST_ROW_BYTE + r * MAP_WIDTH for r in (start, stop))
        for attempt in range(1, 4):
            try:
                request = Request(URL, headers={"Range": f"bytes={a}-{b - 1}", "If-Match": ETAG})
                with urlopen(request, timeout=60, context=tls) as response:
                    data = response.read()
                    if response.status != 206 or len(data) != b - a:
                        raise OSError(f"rows {start}-{stop}: status {response.status}, {len(data)} bytes")
                return np.frombuffer(data, np.uint8).reshape(stop - start, MAP_WIDTH)
            except OSError:
                if attempt == 3:
                    raise

    with ThreadPoolExecutor(6) as pool:
        block = np.concatenate(list(pool.map(rows, range(first, last, 100))))
    print(f"downloaded rows {first} to {last - 1}: {block.nbytes / 1e6:.0f} MB")
    block.tofile(DATA / f"rows_{first}_{last}.bin")
    x0 = int(left) - MARGIN
    piece = Image.fromarray(block[:, x0:x0 + SIZE + 2 * MARGIN + 1])
    box = (left - x0, top - first, left - x0 + SIZE, top - first + SIZE)
    region = piece.resize((SIZE, SIZE), Image.Resampling.LANCZOS, box=box)
    region.save(REGION_FILES["usgs"])
    print(f"saved {REGION_FILES['usgs']}, empty pixels: {(np.asarray(region) == 0).sum()}")


def make_shifted() -> None:
    """The normal wobble: the Trek region, half a pixel to the left and up."""
    DATA.mkdir(parents=True, exist_ok=True)
    trek = cv2.imread(str(REGION_FILES["trek"]), cv2.IMREAD_GRAYSCALE)
    move = np.float32([[1, 0, -0.5], [0, 1, -0.5]])
    moved = cv2.warpAffine(trek, move, (SIZE, SIZE), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    cv2.imwrite(str(REGION_FILES["shifted"]), moved)


def detect_side(side: str) -> None:
    from detection import detect
    from huggingface_hub import hf_hub_download
    from live_model import fetch_weights, load_live_model

    if side == "shifted":
        make_shifted()
    region = Image.open(REGION_FILES[side])
    tiles = WORK / side
    tiles.mkdir(parents=True, exist_ok=True)
    live = load_live_model()
    weights, back, merged = fetch_weights(live, download=hf_hub_download), 0.5 if side == "shifted" else 0.0, []
    for y in offsets(SIZE):
        for x in offsets(SIZE):
            path = tiles / f"x{x:04d}_y{y:04d}.png"
            region.crop((x, y, x + TILE, y + TILE)).save(path)
            for d in detect(str(path), weights, imgsz=live.imgsz, conf=live.cutoff):
                box = to_region_box(d.xyxy, x, y, SIZE)
                if box is not None:
                    merged.append({"xyxy": [v + back for v in box], "confidence": d.confidence})
    (WORK / f"{side}.json").write_text(json.dumps(merged))
    print(f"{side}: {len(merged)} merged detections")


def shift_between(a: np.ndarray, b: np.ndarray) -> float:
    """How far b is moved from a, in pixels. ECC tries small moves until the images agree best.

    Phase correlation was the first choice, but it read 0.98 px for a known shift of 0.71 px.
    """
    move = np.eye(2, 3, dtype=np.float32)
    stop = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 200, 1e-7)
    _, move = cv2.findTransformECC(a, b, move, cv2.MOTION_TRANSLATION, stop, None, 5)
    return math.hypot(move[0, 2], move[1, 2])


def shifts(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    """Whole-region shift, then the median and the worst of a 5 x 5 grid of patches."""
    n = SIZE // 5
    patches = [shift_between(a[y:y + n, x:x + n], b[y:y + n, x:x + n])
               for y in range(0, SIZE, n) for x in range(0, SIZE, n)]
    return shift_between(a, b), float(np.median(patches)), max(patches)


def report() -> int:
    from detection_types import Detection
    from matching import match_detections

    images = {s: cv2.imread(str(p), cv2.IMREAD_GRAYSCALE) for s, p in REGION_FILES.items()}
    found = {s: json.loads((WORK / f"{s}.json").read_text()) for s in REGION_FILES}

    def share(other: str) -> tuple[int, float]:
        detections = [Detection(tuple(d["xyxy"]), d["confidence"]) for d in found[other]]
        hits = len(match_detections(detections, [tuple(d["xyxy"]) for d in found["trek"]], IOU).hits)
        return hits, 200 * hits / (len(found["trek"]) + len(found[other]))

    print("SELF-CHECKS")
    known = shifts(images["trek"], images["shifted"])
    print(f"  Trek merged detections: {len(found['trek'])} (must be {KNOWN_TREK_COUNT})")
    print(f"  known shift is {math.hypot(.5, .5):.3f} px, measured {known[0]:.3f} px, patch median {known[1]:.3f} px")
    if len(found["trek"]) != KNOWN_TREK_COUNT or abs(known[0] - math.hypot(.5, .5)) > 0.1:
        print("  STOP: the comparison itself is not working")
        return 2

    whole, median, worst = shifts(images["trek"], images["usgs"])
    count = len(found["usgs"])
    wobble_hits, wobble = share("shifted")
    usgs_hits, usgs = share("usgs")
    checks = [
        ("1 position", max(whole, median) <= MAX_SHIFT_PX,
         f"whole region {whole:.3f} px, patch median {median:.3f} px (limit {MAX_SHIFT_PX}); worst patch {worst:.3f} px"),
        ("2 count", COUNT_RANGE[0] <= count <= COUNT_RANGE[1],
         f"{count} against {len(found['trek'])}, {100 * (count / len(found['trek']) - 1):+.1f}% (allowed {COUNT_RANGE[0]} to {COUNT_RANGE[1]})"),
        ("3 same craters", wobble - usgs <= MAX_SHARE_DROP,
         f"USGS {usgs:.1f}% ({usgs_hits} matched), wobble {wobble:.1f}% ({wobble_hits} matched, {len(found['shifted'])} found), "
         f"{wobble - usgs:+.1f} points lower (limit {MAX_SHARE_DROP})"),
    ]
    print("CHECKS")
    for name, ok, text in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {text}")
    print("FOR INFORMATION")
    for side in ("trek", "usgs"):
        print(f"  {side}: brightness {images[side].mean():.1f}, contrast (std) {images[side].std():.1f}")
    for name, keep in (("2 km and up", True), ("under 2 km", False)):
        counts = {s: sum(passes_size_floor(d["xyxy"]) == keep for d in found[s]) for s in found}
        print(f"  {name}: " + ", ".join(f"{s} {n}" for s, n in counts.items()))
    correlation = np.corrcoef(images["trek"].ravel(), images["usgs"].ravel())[0, 1]
    print(f"  pixel correlation {correlation:.4f}")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    command = sys.argv[1:]
    if command == ["fetch"]:
        fetch()
    elif len(command) == 2 and command[0] == "detect" and command[1] in REGION_FILES:
        detect_side(command[1])
    elif command == ["report"]:
        sys.exit(report())
    else:
        sys.exit(__doc__)
