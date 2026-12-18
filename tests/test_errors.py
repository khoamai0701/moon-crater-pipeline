import pytest

from errors import classify_false_positive, classify_miss

TRUTH = (0, 0, 100, 100)
FAR = (500, 500, 600, 600)
OVERLAPS_30_PERCENT = (0, 0, 100, 30)  # shares 30% of the union with TRUTH
NEARLY_SAME = (5, 5, 100, 100)


def test_second_box_on_a_found_crater_is_a_duplicate():
    assert classify_false_positive(NEARLY_SAME, [TRUTH], [TRUTH]) == "duplicate"


def test_box_that_partly_overlaps_a_label_is_a_poor_box():
    assert classify_false_positive(OVERLAPS_30_PERCENT, [TRUTH], []) == "poor_box"


def test_box_near_no_label_is_background():
    assert classify_false_positive(FAR, [TRUTH], []) == "background"
    assert classify_false_positive(FAR, [], []) == "background"


def test_best_overlap_decides_which_label_counts():
    other = (400, 400, 450, 450)
    assert classify_false_positive(OVERLAPS_30_PERCENT, [other, TRUTH], []) == "poor_box"


def test_miss_with_a_weak_detection_is_low_confidence():
    assert classify_miss(TRUTH, [], [NEARLY_SAME]) == "low_confidence"


def test_miss_with_a_badly_fitting_detection_is_a_poor_box():
    assert classify_miss(TRUTH, [OVERLAPS_30_PERCENT], []) == "poor_box"


def test_miss_with_nothing_nearby_is_never_detected():
    assert classify_miss(TRUTH, [FAR], [FAR]) == "never_detected"
    assert classify_miss(TRUTH, [], []) == "never_detected"
