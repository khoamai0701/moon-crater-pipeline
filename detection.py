from __future__ import annotations

from functools import lru_cache

from ultralytics import YOLO

from config import CONFIDENCE_CUTOFF
from detection_types import Detection


@lru_cache(maxsize=1)
def load_model(weights_path: str) -> YOLO:
    return YOLO(weights_path)


def detect(image_path: str, weights_path: str, imgsz: int = 640, conf: float = CONFIDENCE_CUTOFF) -> list[Detection]:
    model = load_model(weights_path)
    result = model.predict(image_path, imgsz=imgsz, conf=conf, verbose=False)[0]
    return [
        Detection(xyxy=tuple(box.tolist()), confidence=float(score))
        for box, score in zip(result.boxes.xyxy, result.boxes.conf)
    ]
