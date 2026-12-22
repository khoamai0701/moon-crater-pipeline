"""The eval gate, tested on real per-tile counts and on two made-up candidates.

What decide() receives, in plain words
--------------------------------------
  candidate, live   Scores(f1, detections_per_label): each model's F1 on val, and how many
                    detections it makes for each labeled crater (1.0 = as many as there are).
  interval          (low, high): the 95% range of "candidate F1 minus live F1" when the 450
                    val tiles are drawn again at random 1,000 times. If the whole range is
                    above 0 the gain is more than which-tiles luck.
  margin            how much better the candidate must be, default 0.01 F1.
  ratio_range       guardrail: detections per labeled crater must stay inside (0.9, 1.1).

It returns Verdict(passed, reason): a yes or no, and one plain sentence saying why.

The tests that call decide() fail until you write it. The others already pass.
"""
import json
from pathlib import Path

import numpy as np
import pytest

import model_gate
from model_gate import Scores, TileCounts, Verdict, decide, evaluate, load_counts, scores_from_counts

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "gate"


def real(name: str) -> TileCounts:
    return load_counts(FIXTURES / f"{name}.json")


def improved(live: TileCounts, hit_share: float, extra_detections_share: float) -> TileCounts:
    """A made-up candidate: in each tile, find `hit_share` of the missed craters, and add
    false detections equal to `extra_detections_share` of the tile's labels. Deterministic."""
    counts = live.counts.copy()
    hits, detections, labels = counts[:, 0], counts[:, 1], counts[:, 2]
    new_hits = np.round(hit_share * (labels - hits)).astype(np.int64)
    extra = np.round(extra_detections_share * labels).astype(np.int64)
    counts[:, 0] = hits + new_hits
    counts[:, 1] = detections + new_hits + extra
    return TileCounts(live.names, counts)


# A clear, clean gain: finds 10% of the missed craters, adds no false detections.
def good_candidate() -> TileCounts:
    return improved(real("live_original_640"), hit_share=0.10, extra_detections_share=0.0)


# A big F1 gain bought with too many detections: about 1.15 per labeled crater.
def too_noisy_candidate() -> TileCounts:
    return improved(real("live_original_640"), hit_share=0.35, extra_detections_share=0.088)


# ---- plumbing: these pass without decide() ---------------------------------------------------

def test_the_live_fixture_matches_the_scores_recorded_in_model_json():
    recorded = json.loads((ROOT / "model.json").read_text())["val"]
    hits, detections, labels = real("live_original_640").counts.sum(axis=0)
    assert (hits, detections, labels) == (recorded["hits"], recorded["detections"], recorded["labels"])
    assert scores_from_counts(real("live_original_640").counts).f1 == pytest.approx(recorded["f1"], abs=5e-5)


def test_all_fixtures_cover_the_same_val_tiles():
    names = real("live_original_640").names
    assert len(names) == 450
    assert real("rejected_lr0.001_640").names == names
    assert real("rejected_960").names == names


def test_the_real_rejected_runs_have_the_scores_the_plan_records():
    assert scores_from_counts(real("rejected_lr0.001_640").counts).f1 == pytest.approx(0.6509, abs=5e-5)
    assert scores_from_counts(real("rejected_960").counts).f1 == pytest.approx(0.6979, abs=5e-5)


def test_the_made_up_candidates_are_what_they_claim_to_be():
    live = scores_from_counts(real("live_original_640").counts)
    good = scores_from_counts(good_candidate().counts)
    noisy = scores_from_counts(too_noisy_candidate().counts)
    assert good.f1 - live.f1 > 0.015 and 0.9 <= good.detections_per_label <= 1.1
    assert noisy.f1 - live.f1 > 0.02 and noisy.detections_per_label > 1.12


def test_a_test_split_counts_file_is_refused(tmp_path):
    path = tmp_path / "test_counts.json"
    path.write_text(json.dumps({"split": "test", "tiles": [], "counts": []}))
    with pytest.raises(ValueError, match="test stays sealed"):
        load_counts(path)


def test_counts_over_different_tiles_cannot_be_paired(monkeypatch):
    live = real("live_original_640")
    other = TileCounts(["x"] * len(live.names), live.counts)
    monkeypatch.setattr(model_gate, "decide", lambda *a, **k: pytest.fail("decide must not be reached"))
    with pytest.raises(ValueError, match="same tiles"):
        evaluate(live, other)


def test_the_bootstrap_interval_of_a_model_against_itself_is_exactly_zero(monkeypatch):
    seen = {}
    monkeypatch.setattr(model_gate, "decide", lambda c, l, interval, *a: seen.setdefault("i", interval) or Verdict(False, ""))
    live = real("live_original_640")
    evaluate(live, live)
    assert seen["i"] == (0.0, 0.0)


# ---- the rule on hand-made numbers (need decide) ---------------------------------------------

LIVE = Scores(f1=0.70, detections_per_label=0.95)


def candidate(f1: float, ratio: float = 0.95) -> Scores:
    return Scores(f1=f1, detections_per_label=ratio)


def test_a_clear_gain_with_an_interval_above_zero_passes():
    assert decide(candidate(0.72), LIVE, (0.012, 0.028)).passed


def test_a_gain_under_the_margin_fails_even_if_it_is_real():
    assert not decide(candidate(0.708), LIVE, (0.002, 0.014)).passed


def test_a_gain_over_the_margin_whose_interval_includes_zero_fails_as_noise():
    assert not decide(candidate(0.72), LIVE, (-0.003, 0.043)).passed


def test_a_gain_of_exactly_the_margin_passes_even_when_subtraction_lands_a_hair_under():
    # 0.69 - 0.68 is 0.009999999999999898 in floating point, not 0.01. "At least 0.01" should still pass.
    assert decide(candidate(0.69), Scores(0.68, 0.95), (0.004, 0.016)).passed


@pytest.mark.parametrize("ratio", [0.85, 1.15])
def test_detections_per_label_outside_the_range_fails_the_guardrail(ratio):
    verdict = decide(candidate(0.74, ratio), LIVE, (0.03, 0.05))
    assert not verdict.passed and "guardrail" in verdict.reason


@pytest.mark.parametrize("ratio", [0.9, 1.1])
def test_detections_per_label_exactly_at_the_edge_is_allowed(ratio):
    assert decide(candidate(0.74, ratio), LIVE, (0.03, 0.05)).passed


# ---- the rule on the real and made-up candidates (need decide) --------------------------------

def test_the_live_model_against_itself_fails_with_no_gain():
    live = real("live_original_640")
    report = evaluate(live, live)
    assert not report.verdict.passed
    assert "no gain" in report.verdict.reason


def test_the_lr0_001_run_is_rejected():
    report = evaluate(real("live_original_640"), real("rejected_lr0.001_640"))
    assert not report.verdict.passed


def test_the_960_run_is_rejected():
    report = evaluate(real("live_original_640"), real("rejected_960"))
    assert not report.verdict.passed


def test_a_made_up_candidate_with_a_clear_clean_gain_passes():
    report = evaluate(real("live_original_640"), good_candidate())
    assert report.verdict.passed, report.verdict.reason


def test_a_made_up_candidate_with_a_good_f1_that_breaks_the_guardrail_fails():
    report = evaluate(real("live_original_640"), too_noisy_candidate())
    assert report.candidate.f1 - report.live.f1 > 0.02   # the F1 really is good
    assert not report.verdict.passed
    assert "guardrail" in report.verdict.reason


# ---- a model's own best cutoff -----------------------------------------------------------------

def one_tile(hits: int, detections: int, labels: int) -> np.ndarray:
    return np.array([[hits, detections, labels]])


def test_the_best_cutoff_is_the_one_with_the_highest_f1():
    by_cutoff = {0.2: one_tile(60, 100, 100), 0.3: one_tile(70, 100, 100), 0.4: one_tile(50, 60, 100)}
    assert model_gate.pick_best_cutoff(by_cutoff) == 0.3


def test_among_cutoffs_within_0_002_of_the_best_the_one_nearest_one_detection_per_label_wins():
    # F1 0.7000 at 0.2 (ratio 1.2), 0.6990 at 0.3 (ratio 1.0): tied, so 0.3 wins on the ratio.
    by_cutoff = {0.2: one_tile(770, 1200, 1000), 0.3: one_tile(699, 1000, 1000), 0.4: one_tile(500, 600, 1000)}
    assert model_gate.pick_best_cutoff(by_cutoff) == 0.3
    # Not tied (0.01 apart): the higher F1 wins even though its ratio is worse.
    by_cutoff = {0.2: one_tile(770, 1200, 1000), 0.3: one_tile(690, 1000, 1000)}
    assert model_gate.pick_best_cutoff(by_cutoff) == 0.2
