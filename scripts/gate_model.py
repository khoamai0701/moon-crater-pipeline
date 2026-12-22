"""Should this candidate model replace the live one? Exit 0 = pass, 1 = fail, 2 = could not run.

A thin wrapper: it gets the candidate's saved val detections (running
scripts/collect_detections.py first if they do not exist yet), turns both models into
per-tile counts, and hands them to model_gate.evaluate(). Val only; test stays sealed.

    python scripts/gate_model.py --weights runs/seed0_img960_lr0.0001/weights/best.pt --imgsz 960
    python scripts/gate_model.py --detections output/val_detections_some_run.json --cutoff 0.25

The live model is the one in model.json, scored from output/val_detections.json at its
cutoff and the size floor recorded there. The candidate is scored at its own best cutoff
(see model_gate.pick_best_cutoff) unless --cutoff is given.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from bootstrap_compare import load_val, tile_counts
from collect_detections import output_name
from live_model import load_live_model
from model_gate import CUTOFF_GRID, MARGIN, TileCounts, evaluate, pick_best_cutoff

LIVE_DETECTIONS = ROOT / "output" / "val_detections.json"


def count_tiles(tiles: dict[str, dict], cutoff: float, min_size: float) -> TileCounts:
    names = sorted(tiles)
    return TileCounts(names, np.array([tile_counts(tiles[name], cutoff, min_size) for name in names]))


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(2)  # 2, so "could not run" is never mistaken for 1, "ran and failed"


def candidate_file(args: argparse.Namespace) -> Path:
    if args.detections is not None:
        return args.detections
    saved = ROOT / "output" / output_name("val", str(args.weights), args.imgsz)
    if saved.exists():
        print(f"reusing saved val results: {saved.name}")
        return saved
    print(f"no saved results for these weights; running collect_detections.py on val ({args.imgsz} px)")
    command = [sys.executable, str(ROOT / "scripts" / "collect_detections.py"), "val",
               "--weights", str(args.weights), "--imgsz", str(args.imgsz)]
    if subprocess.run(command).returncode != 0:
        fail("collect_detections.py failed")
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--weights", type=Path, help="candidate .pt file")
    source.add_argument("--detections", type=Path, help="candidate's saved val detections instead")
    parser.add_argument("--imgsz", type=int, default=640, help="image size the candidate runs at")
    parser.add_argument("--cutoff", type=float, default=None, help="candidate cutoff (default: its own best on val)")
    parser.add_argument("--live", type=Path, default=None, help="live model's saved val detections")
    parser.add_argument("--margin", type=float, default=MARGIN)
    parser.add_argument("--resamples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    if args.weights is not None and not args.weights.is_file():
        fail(f"weights file not found: {args.weights}")
    live_model = load_live_model()
    floor = live_model.val["min_size_px"]  # every comparison uses the same size floor

    live_path = args.live or LIVE_DETECTIONS
    if not live_path.exists():
        fail(f"{live_path} not found: run  python scripts/collect_detections.py val")
    candidate_path = candidate_file(args)
    try:
        live_tiles, candidate_tiles = load_val(live_path), load_val(candidate_path)
    except SystemExit as error:  # load_val refuses anything but the val split
        fail(str(error))

    live = count_tiles(live_tiles, live_model.cutoff, floor)
    if args.live is None:  # the default file must still be the model.json model's results
        recorded = live_model.val
        totals = tuple(int(n) for n in live.counts.sum(axis=0))
        if totals != (recorded["hits"], recorded["detections"], recorded["labels"]):
            fail(f"{live_path.name} does not match the scores recorded in model.json {totals}: "
                 "re-run collect_detections.py for the live model, or update model.json")

    cutoff = args.cutoff
    if cutoff is None:
        cutoff = pick_best_cutoff({c: count_tiles(candidate_tiles, c, floor).counts for c in CUTOFF_GRID})
    candidate = count_tiles(candidate_tiles, cutoff, floor)
    try:
        report = evaluate(live, candidate, args.resamples, args.seed, args.margin)
    except ValueError as error:
        fail(str(error))

    low, high = report.interval
    print(f"live       F1 {report.live.f1:.4f}  detections/label {report.live.detections_per_label:.2f}"
          f"  (cutoff {live_model.cutoff:g}, size floor {floor} px)")
    print(f"candidate  F1 {report.candidate.f1:.4f}  detections/label {report.candidate.detections_per_label:.2f}"
          f"  (cutoff {cutoff:g}, {candidate_path.name})")
    print(f"difference {report.candidate.f1 - report.live.f1:+.4f}  95% interval {low:+.4f} to {high:+.4f}"
          f"  ({args.resamples} resamples, seed {args.seed})")
    print(f"{'PASS' if report.verdict.passed else 'FAIL'}: {report.verdict.reason}")
    sys.exit(0 if report.verdict.passed else 1)


if __name__ == "__main__":
    main()
