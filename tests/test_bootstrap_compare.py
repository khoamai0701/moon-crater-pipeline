import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "bootstrap_compare.py"


def square(x: float, y: float, size: float = 40) -> list[float]:
    return [x, y, x + size, y + size]


def write_detections(path: Path, split: str = "val") -> Path:
    """Three different tiles, so that which tiles get drawn changes the score."""
    tiles = [
        {   # two hits, one false positive, one weak detection (a miss at cutoff 0.30)
            "tile": "tile_0.jpg",
            "truth": [square(10, 10), square(200, 200), square(400, 50)],
            "detections": [
                {"xyxy": square(10, 10), "confidence": 0.9},
                {"xyxy": square(200, 200), "confidence": 0.5},
                {"xyxy": square(300, 300), "confidence": 0.8},
                {"xyxy": square(400, 50), "confidence": 0.1},
            ],
        },
        {   # everything found, nothing extra
            "tile": "tile_1.jpg",
            "truth": [square(50, 50), square(300, 100)],
            "detections": [
                {"xyxy": square(50, 50), "confidence": 0.7},
                {"xyxy": square(300, 100), "confidence": 0.6},
            ],
        },
        {   # nothing found, two false positives
            "tile": "tile_2.jpg",
            "truth": [square(100, 100)],
            "detections": [
                {"xyxy": square(400, 400), "confidence": 0.9},
                {"xyxy": square(500, 100), "confidence": 0.8},
            ],
        },
    ]
    path.write_text(json.dumps({"split": split, "lowest_conf": 0.05, "tiles": tiles}))
    return path


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)


def test_identical_files_give_exactly_zero(tmp_path):
    saved = write_detections(tmp_path / "val.json")
    result = run("--a", str(saved), "--b", str(saved), "--resamples", "200")
    assert result.returncode == 0, result.stderr
    assert "F1 difference (B minus A): +0.0000" in result.stdout
    assert "95% interval of the difference: +0.0000 to +0.0000" in result.stdout


def test_the_test_split_is_refused(tmp_path):
    sealed = write_detections(tmp_path / "test.json", split="test")
    result = run("--a", str(sealed), "--b", str(sealed))
    assert result.returncode != 0
    assert "test stays sealed" in result.stderr
