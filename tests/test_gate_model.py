"""scripts/gate_model.py end to end on tiny made-up detection files: exit codes and messages."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "gate_model.py"


def square(x: float, y: float, size: float = 40) -> list[float]:
    return [x, y, x + size, y + size]


def write(path: Path, finds_everything: bool, split: str = "val") -> Path:
    """Three tiles, each with two labeled craters. The model either finds both or nothing."""
    tiles = []
    for number in range(3):
        truth = [square(10, 10), square(200, 200)]
        detections = [{"xyxy": box, "confidence": 0.9} for box in truth] if finds_everything else []
        tiles.append({"tile": f"tile_{number}.jpg", "truth": truth, "detections": detections})
    path.write_text(json.dumps({"split": split, "tiles": tiles}))
    return path


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_a_clearly_better_candidate_exits_0_and_says_pass(tmp_path):
    live = write(tmp_path / "live.json", finds_everything=False)
    better = write(tmp_path / "better.json", finds_everything=True)
    result = run("--live", live, "--detections", better, "--cutoff", 0.3)
    assert result.returncode == 0, result.stderr
    assert "PASS" in result.stdout


def test_a_candidate_no_better_than_live_exits_1_and_says_why(tmp_path):
    live = write(tmp_path / "live.json", finds_everything=True)
    result = run("--live", live, "--detections", live, "--cutoff", 0.3)
    assert result.returncode == 1
    assert "FAIL: no gain" in result.stdout


def test_a_test_split_file_exits_2_not_1(tmp_path):
    live = write(tmp_path / "live.json", finds_everything=False)
    sealed = write(tmp_path / "sealed.json", finds_everything=True, split="test")
    result = run("--live", live, "--detections", sealed, "--cutoff", 0.3)
    assert result.returncode == 2
    assert "test stays sealed" in result.stderr


def test_missing_weights_exits_2(tmp_path):
    result = run("--weights", tmp_path / "nope.pt")
    assert result.returncode == 2
    assert "not found" in result.stderr


def test_the_live_file_must_match_model_json_unless_one_is_named(tmp_path, monkeypatch):
    # The default live file is output/val_detections.json, which CI does not have.
    # With a made-up file in its place and no --live, the recorded scores cannot match.
    sys.path.insert(0, str(SCRIPT.parent))
    import gate_model
    fake = write(tmp_path / "val_detections.json", finds_everything=False)
    monkeypatch.setattr(gate_model, "LIVE_DETECTIONS", fake)
    monkeypatch.setattr(sys, "argv", ["gate_model.py", "--detections", str(fake), "--cutoff", "0.3"])
    try:
        gate_model.main()
    except SystemExit as stop:
        assert stop.code == 2
    else:
        raise AssertionError("expected the live-file check to stop the script")
