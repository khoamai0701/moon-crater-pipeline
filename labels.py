from __future__ import annotations

BBox = tuple[float, float, float, float]


def load_yolo_labels(path: str, img_width: int, img_height: int) -> list[BBox]:
    boxes: list[BBox] = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            _, x_center, y_center, width, height = (float(v) for v in line.split())
            x_center *= img_width
            y_center *= img_height
            width *= img_width
            height *= img_height
            boxes.append(
                (
                    x_center - width / 2,
                    y_center - height / 2,
                    x_center + width / 2,
                    y_center + height / 2,
                )
            )
    return boxes
