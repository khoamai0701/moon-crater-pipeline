import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from detection_types import Detection
from matching import iou, match_detections


def test_iou_perfect_overlap_and_no_overlap():
    box = (0.0, 0.0, 10.0, 10.0)
    assert iou(box, box) == 1.0
    assert iou(box, (20.0, 20.0, 30.0, 30.0)) == 0.0


def test_match_detections_hits_misses_false_positives():
    detections = [
        Detection(xyxy=(10.0, 10.0, 20.0, 20.0), confidence=0.9),
        Detection(xyxy=(100.0, 100.0, 110.0, 110.0), confidence=0.8),
    ]
    ground_truth = [
        (10.0, 10.0, 20.0, 20.0),
        (200.0, 200.0, 210.0, 210.0),
    ]

    report = match_detections(detections, ground_truth, iou_threshold=0.5)

    assert [d for d, _ in report.hits] == [detections[0]]
    assert report.misses == [(200.0, 200.0, 210.0, 210.0)]
    assert report.false_positives == [detections[1]]
    assert report.precision == 0.5
    assert report.recall == 0.5


def test_precision_and_recall_are_zero_when_there_is_nothing_to_count():
    report = match_detections([], [])

    assert report.precision == 0.0
    assert report.recall == 0.0
