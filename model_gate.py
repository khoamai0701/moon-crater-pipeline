"""The eval gate: should a candidate model replace the live one?

Works on per-tile counts (hits, detections, labels) from val, so it needs no model and no
images. The pieces:

  load_counts      read a fixture or saved counts file
  evaluate         score both, run the paired bootstrap, ask decide() for the verdict
  decide           THE RULE (yours to write)

The rule is the adoption rule from docs/finetune_plan.md, made reusable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scoring import f1_from_totals, paired_bootstrap

MARGIN = 0.01                # the candidate must beat the live model by at least this much F1
RATIO_RANGE = (0.9, 1.1)     # guardrail: detections per labeled crater must stay in this range


@dataclass(frozen=True)
class Scores:
    f1: float
    detections_per_label: float


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reason: str  # one plain sentence a person can act on


@dataclass(frozen=True)
class TileCounts:
    names: list[str]
    counts: np.ndarray  # one row per tile: hits, detections, labels


@dataclass(frozen=True)
class GateReport:
    live: Scores
    candidate: Scores
    interval: tuple[float, float]  # 95% interval of (candidate F1 - live F1) over tiles
    verdict: Verdict


def load_counts(path: Path) -> TileCounts:
    """Read a counts file (see scripts/make_gate_fixtures.py). Only the val split is accepted."""
    saved = json.loads(Path(path).read_text())
    if saved["split"] != "val":
        raise ValueError(f"{path} is the {saved['split']} split. Decisions use val only; test stays sealed.")
    return TileCounts(names=saved["tiles"], counts=np.array(saved["counts"], dtype=np.int64))


def scores_from_counts(counts: np.ndarray) -> Scores:
    hits, detections, labels = counts.sum(axis=0)
    return Scores(f1=float(f1_from_totals(counts.sum(axis=0))), detections_per_label=float(detections / labels))


CUTOFF_GRID = [round(0.05 * step, 2) for step in range(1, 19)]  # 0.05 to 0.90
TIE_WINDOW = 0.002  # cutoffs this close to the best F1 count as tied (docs/finetune_plan.md)


def pick_best_cutoff(counts_by_cutoff: dict[float, np.ndarray]) -> float:
    """A model's own best cutoff: the highest F1; among cutoffs within 0.002 of it,
    the one whose detections per labeled crater is closest to 1."""
    scores = {cutoff: scores_from_counts(counts) for cutoff, counts in counts_by_cutoff.items()}
    best_f1 = max(score.f1 for score in scores.values())
    tied = [cutoff for cutoff, score in scores.items() if best_f1 - score.f1 <= TIE_WINDOW]
    return min(tied, key=lambda cutoff: abs(scores[cutoff].detections_per_label - 1))


def decide(
    candidate: Scores,
    live: Scores,
    interval: tuple[float, float],
    margin: float = MARGIN,
    ratio_range: tuple[float, float] = RATIO_RANGE,
) -> Verdict:
    """Pass or fail a candidate against the live model. See the explanation in the docstring
    of tests/test_model_gate.py for what each input means.
    """
    gain = round(candidate.f1 - live.f1, 4)
    low, _ = interval  # only the low end matters: is the whole range above 0?

    if gain <= 0:
        return Verdict(False, f"no gain: F1 changed by {gain:+.4f} against the live model")
    elif gain < margin:
        return Verdict(False, f"not enough gain: {gain:+.4f} is under the margin of {margin:g}")
    elif candidate.detections_per_label < ratio_range[0]:
        return Verdict(False, f"guardrail: {candidate.detections_per_label:.2f} detections per label is below the {ratio_range[0]:g} limit")
    elif candidate.detections_per_label > ratio_range[1]:
        return Verdict(False, f"guardrail: {candidate.detections_per_label:.2f} detections per label is above the {ratio_range[1]:g} limit")
    elif low <= 0:
        return Verdict(False, f"not enough evidence: gain {gain:+.4f}, but the interval starts at {low:+.4f}, so it could be tile luck")
    else:
        return Verdict(
            True,
            f"gain {gain:+.4f} (margin {margin:g}), interval low {low:+.4f}, "
            f"detections per label {candidate.detections_per_label:.2f}",
        )
    


def evaluate(
    live: TileCounts,
    candidate: TileCounts,
    resamples: int = 1000,
    seed: int = 0,
    margin: float = MARGIN,
    ratio_range: tuple[float, float] = RATIO_RANGE,
) -> GateReport:
    """Score both sides, measure the which-tiles noise, and get the verdict from decide()."""
    if live.names != candidate.names:
        raise ValueError("the two count files are not over the same tiles, so they cannot be paired")
    live_scores = scores_from_counts(live.counts)
    candidate_scores = scores_from_counts(candidate.counts)

    live_draws, candidate_draws = paired_bootstrap(live.counts, candidate.counts, resamples, seed)
    low, high = np.percentile(candidate_draws - live_draws, [2.5, 97.5])
    interval = (float(low), float(high))

    verdict = decide(candidate_scores, live_scores, interval, margin, ratio_range)
    return GateReport(live_scores, candidate_scores, interval, verdict)
