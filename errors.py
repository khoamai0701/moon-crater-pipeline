"""Sort the model's mistakes into types, to see what kind of errors it makes."""
from __future__ import annotations

from matching import BBox, iou

MATCH_IOU = 0.5  # this much overlap counts as "the same crater"
NEAR_IOU = 0.1   # less overlap than this means "nowhere near"



def classify_false_positive(det: BBox, truth: list[BBox], matched_truth: list[BBox]) -> str:
    """Say why a detection counted as a false positive.

    det:           the detection's box.
    truth:         every labeled box in the tile.
    matched_truth: the labeled boxes that some detection already matched.

    Returns one of:
      "duplicate"  - it overlaps (MATCH_IOU or more) a labeled box that was already matched,
                     so it is a second box on a crater that is already found.
      "poor_box"   - its best overlap with a labeled box is from NEAR_IOU up to MATCH_IOU:
                     probably the right crater, with a box that doesn't fit.
      "background" - its best overlap with every labeled box is under NEAR_IOU:
                     nowhere near a label.
    """
    matched_scores = [iou(det, label) for label in matched_truth]
    all_scores = [iou(det, label) for label in truth]

    best_matched = max(matched_scores, default=0)
    best_overall = max(all_scores, default=0)
    if best_matched >= MATCH_IOU:
        return "duplicate"
    elif NEAR_IOU <= best_overall < MATCH_IOU:
        return "poor_box"
    else:
        return "background"



def classify_miss(truth_box: BBox, kept: list[BBox], below_cutoff: list[BBox]) -> str:
    """Say why a labeled crater was missed.

    truth_box:    the labeled crater that no detection matched.
    kept:         boxes of detections at or above the confidence cutoff.
    below_cutoff: boxes of detections under the cutoff (but still saved).

    Returns one of:
      "poor_box"       - some kept detection overlaps it from NEAR_IOU up to MATCH_IOU.
      "low_confidence" - no kept detection is near it, but a below-cutoff detection
                         overlaps it by MATCH_IOU or more: a lower cutoff would have found it.
      "never_detected" - neither of the above.
    """
    kept_scores = [iou(truth_box, kept_box) for kept_box in kept]
    below_scores = [iou(truth_box, below_box) for below_box in below_cutoff]

    best_kept = max(kept_scores, default=0)
    best_below = max(below_scores, default=0)

    if NEAR_IOU <= best_kept < MATCH_IOU:
        return "poor_box"
    elif best_below >= MATCH_IOU:
        return "low_confidence"
    else:
        return "never_detected"
