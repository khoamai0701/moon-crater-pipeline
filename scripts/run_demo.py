from __future__ import annotations

import os
import sys

import cv2
from huggingface_hub import hf_hub_download
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import CONFIDENCE_CUTOFF
from detection import detect
from labels import load_yolo_labels
from matching import match_detections

DATASET_REPO = "mvdelibas/ay-krater-lro-wac-robbins-v1"
MODEL_REPO = "mvdelibas/ay-krater-lro-wac-yolo11s-v1"
SAMPLE_IMAGE = "images/test/lay_test_0000.jpg"
SAMPLE_LABEL = "labels/test/lay_test_0000.txt"


def main() -> None:
    image_path = hf_hub_download(DATASET_REPO, SAMPLE_IMAGE, repo_type="dataset")
    label_path = hf_hub_download(DATASET_REPO, SAMPLE_LABEL, repo_type="dataset")
    weights_path = hf_hub_download(MODEL_REPO, "ay_krater_yolo11s.pt")

    with Image.open(image_path) as img:
        img_w, img_h = img.size

    detections = detect(image_path, weights_path, imgsz=640, conf=CONFIDENCE_CUTOFF)
    ground_truth = load_yolo_labels(label_path, img_w, img_h)
    report = match_detections(detections, ground_truth, iou_threshold=0.5)

    print(f"image size: {img_w}x{img_h}")
    print(f"detections: {len(detections)}")
    print(f"ground truth craters: {len(ground_truth)}")
    print(f"hits: {len(report.hits)}")
    print(f"misses: {len(report.misses)}")
    print(f"false positives: {len(report.false_positives)}")
    print(f"precision: {report.precision:.3f}")
    print(f"recall: {report.recall:.3f}")

    image = cv2.imread(image_path)
    # Colors are BGR. Ground truth is drawn first so predictions sit on top.
    for box in ground_truth:
        x1, y1, x2, y2 = (int(round(v)) for v in box)
        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 0, 255), 1)

    for det in detections:
        x1, y1, x2, y2 = (int(round(v)) for v in det.xyxy)
        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 1)
        cv2.putText(
            image,
            f"{det.confidence:.2f}",
            (x1, max(0, y1 - 3)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.35,
            (0, 255, 0),
            1,
        )

    os.makedirs("output", exist_ok=True)
    out_path = "output/sample_tile_detections.jpg"
    cv2.imwrite(out_path, image)
    print(f"saved annotated image to {out_path}")


if __name__ == "__main__":
    main()
