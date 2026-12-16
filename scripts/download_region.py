"""Download one square region of the LRO WAC mosaic and resize it to 100 m/px."""
from __future__ import annotations

import io
import json
import math
import ssl
from pathlib import Path
from urllib.request import urlopen

import certifi
from PIL import Image

TILE_URL = (
    "https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02"
    "/1.0.0/default/default028mm/{zoom}/{row}/{col}.jpg"
)
ZOOM = 8
SOURCE_TILE = 256
WORLD_WIDTH = 512 * SOURCE_TILE  # source pixels around the equator at this zoom
MOON_RADIUS_M = 1_737_400

# Inside the dataset's 280-310 E test band, so the model never trained on it.
NAME = "region_0N_295E"
CENTER_LAT = 0.0
CENTER_LON_E = 295.0
SIZE = 2880  # 640 + 7 * 320, so tiles with a stride of 320 fit exactly
M_PER_PX = 100.0


def main() -> None:
    # python.org installs of Python don't use the macOS certificates.
    tls = ssl.create_default_context(cafile=certifi.where())
    source_m_per_px = 2 * math.pi * MOON_RADIUS_M / WORLD_WIDTH
    px_per_degree = WORLD_WIDTH / 360

    # The mosaic starts at longitude -180, latitude 90.
    center_x = ((CENTER_LON_E + 180) % 360) * px_per_degree
    center_y = (90 - CENTER_LAT) * px_per_degree
    half = SIZE * M_PER_PX / source_m_per_px / 2
    left, top = center_x - half, center_y - half
    right, bottom = center_x + half, center_y + half

    cols = range(int(left // SOURCE_TILE), int(right // SOURCE_TILE) + 1)
    rows = range(int(top // SOURCE_TILE), int(bottom // SOURCE_TILE) + 1)
    mosaic = Image.new("L", (len(cols) * SOURCE_TILE, len(rows) * SOURCE_TILE))
    print(f"downloading {len(cols) * len(rows)} squares", flush=True)
    for j, row in enumerate(rows):
        for i, col in enumerate(cols):
            url = TILE_URL.format(zoom=ZOOM, row=row, col=col)
            with urlopen(url, timeout=30, context=tls) as response:
                square = Image.open(io.BytesIO(response.read()))
                mosaic.paste(square, (i * SOURCE_TILE, j * SOURCE_TILE))

    # Crop to the exact region and resize to 100 m/px in one step.
    x0 = cols.start * SOURCE_TILE
    y0 = rows.start * SOURCE_TILE
    region = mosaic.resize(
        (SIZE, SIZE),
        Image.Resampling.LANCZOS,
        box=(left - x0, top - y0, right - x0, bottom - y0),
    )

    out_dir = Path(__file__).resolve().parent.parent / "data" / "regions"
    out_dir.mkdir(parents=True, exist_ok=True)
    region.save(out_dir / f"{NAME}.png")
    info = {"center_lat": CENTER_LAT, "center_lon": CENTER_LON_E, "m_per_px": M_PER_PX, "size": SIZE}
    (out_dir / f"{NAME}.json").write_text(json.dumps(info))
    print(f"saved {out_dir / NAME}.png ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
