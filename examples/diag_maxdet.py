"""验证 max_det 是不是那一万多框的根因。

core.postprocess_yolo 默认 max_det=50，而 VisDrone 每图平均 67.9 个目标、
最多 317 个。如果根因是它，把 max_det 放开后检出框数应该上去。
"""

import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "ros2_ws" / "src" / "uav_detector"))

from uav_detector.core import OnnxBackend, postprocess_yolo, merge_outputs  # noqa: E402

ONNX = REPO / "runs" / "full_b12_100e" / "onnx" / "best_640_split.onnx"
VAL = Path(r"D:\datasets\visdrone_yolo\images\val")

# 拿几张图，直接用 OnnxBackend 的底层解码，但换不同 max_det
import cv2  # noqa: E402
from uav_detector.core import letterbox  # noqa: E402

backend = OnnxBackend(str(ONNX), imgsz=640, conf=0.25, iou=0.45)

imgs = sorted(VAL.glob("*.jpg"))[:8]
print(f"{'图':<30} {'max_det=50':>11} {'max_det=300':>12} {'max_det=1000':>13}")
print("-" * 70)

tot = {50: 0, 300: 0, 1000: 0}
for p in imgs:
    bgr = cv2.imread(str(p))
    if bgr is None:
        continue
    canvas, r, left, top = letterbox(bgr, 640)
    blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
    outs = backend.sess.run(None, {backend.name: blob})
    pred = merge_outputs(outs)

    counts = {}
    for md in (50, 300, 1000):
        boxes = postprocess_yolo(pred, r, left, top,
                                 bgr.shape[1], bgr.shape[0],
                                 conf=0.25, iou=0.45, max_det=md)
        counts[md] = len(boxes)
        tot[md] += len(boxes)

    print(f"{p.name[:29]:<30} {counts[50]:>11} {counts[300]:>12} {counts[1000]:>13}")

print("-" * 70)
print(f"{'合计':<30} {tot[50]:>11} {tot[300]:>12} {tot[1000]:>13}")
print()
print("如果 max_det=50 明显小于 300/1000，就确认它是瓶颈。")
