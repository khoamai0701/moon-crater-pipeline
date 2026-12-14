from __future__ import annotations

from ultralytics import YOLO

from detection_types import Detection


def detect(image_path: str, weights_path: str, imgsz: int = 640, conf: float = 0.25) -> list[Detection]:
    model = YOLO(weights_path)
    result = model.predict(image_path, imgsz=imgsz, conf=conf, verbose=False)[0]
    return [
        Detection(xyxy=tuple(box.tolist()), confidence=float(score))
        for box, score in zip(result.boxes.xyxy, result.boxes.conf)
    ]
