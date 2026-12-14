from __future__ import annotations

from dataclasses import dataclass

from detection_types import Detection

BBox = tuple[float, float, float, float]


def iou(box_a: BBox, box_b: BBox) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    inter_w = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    inter_h = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter_area = inter_w * inter_h

    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union_area = area_a + area_b - inter_area

    return inter_area / union_area if union_area > 0.0 else 0.0


@dataclass
class MatchReport:
    hits: list[tuple[Detection, BBox]]
    misses: list[BBox]
    false_positives: list[Detection]

    @property
    def precision(self) -> float:
        total = len(self.hits) + len(self.false_positives)
        return len(self.hits) / total if total else 0.0

    @property
    def recall(self) -> float:
        total = len(self.hits) + len(self.misses)
        return len(self.hits) / total if total else 0.0


def match_detections(
    detections: list[Detection],
    ground_truth: list[BBox],
    iou_threshold: float = 0.5,
) -> MatchReport:
    unmatched_gt = list(ground_truth)
    hits: list[tuple[Detection, BBox]] = []
    false_positives: list[Detection] = []

    for det in sorted(detections, key=lambda d: d.confidence, reverse=True):
        best_iou = 0.0
        best_gt: BBox | None = None
        for gt_box in unmatched_gt:
            score = iou(det.xyxy, gt_box)
            if score > best_iou:
                best_iou = score
                best_gt = gt_box

        if best_gt is not None and best_iou >= iou_threshold:
            hits.append((det, best_gt))
            unmatched_gt.remove(best_gt)
        else:
            false_positives.append(det)

    return MatchReport(hits=hits, misses=unmatched_gt, false_positives=false_positives)
