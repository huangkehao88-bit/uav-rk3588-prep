#!/usr/bin/env python3
"""推理核心：预处理 / 后端 / 后处理。**故意不 import ROS**，方便脱开 ROS 单独测。

两个后端（onnx / rknn）共用同一套 letterbox 与 NMS，板子到了只换后端实例。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Box:
    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    cls: int


def letterbox(bgr: np.ndarray, imgsz: int = 640, pad: int = 114):
    """等比缩放到长边 imgsz，居中填灰边。返回 (画布, 缩放比, 左填充, 上填充)。

    不用直接 resize：下视/前视画面比例一旦不是 1:1，拉抻会让长宽比失真，
    框在缩放到 640 的那一步就已经偏了，后处理再怎么算也救不回来。
    """
    import cv2

    h, w = bgr.shape[:2]
    r = min(imgsz / h, imgsz / w)
    nh, nw = int(round(h * r)), int(round(w * r))
    canvas = np.full((imgsz, imgsz, 3), pad, dtype=np.uint8)
    top, left = (imgsz - nh) // 2, (imgsz - nw) // 2
    canvas[top:top + nh, left:left + nw] = cv2.resize(bgr, (nw, nh))
    return canvas, r, left, top


def merge_outputs(outs: list[np.ndarray]) -> np.ndarray:
    """把多输出（框 / 分数分开，RKNN INT8 必须这么存）沿通道维拼回 (1, 4+nc, N)。

    单输出模型原样返回，这样同一个后端能同时吃拆过的和没拆过的模型。
    """
    if len(outs) == 1:
        return np.asarray(outs[0])
    tensors = [np.asarray(o) if o.ndim == 3 else np.asarray(o)[None] for o in outs]
    return np.concatenate(tensors, axis=1)


class OnnxBackend:
    """VM 阶段的替代后端：同一套预处理/后处理，便于对比 RKNN 的精度。"""

    def __init__(self, model_path: str, imgsz: int = 640):
        import onnxruntime as ort

        self.sess = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.name = self.sess.get_inputs()[0].name
        self.imgsz = imgsz

    def infer(self, bgr: np.ndarray) -> list[Box]:
        canvas, r, left, top = letterbox(bgr, self.imgsz)
        x = canvas[:, :, ::-1].astype(np.float32) / 255.0        # BGR→RGB, /255
        x = x.transpose(2, 0, 1)[None]
        outs = self.sess.run(None, {self.name: x})               # (1, 4+nc, 8400) 或两个张量
        return postprocess_yolo(merge_outputs(outs), r, left, top, bgr.shape[1], bgr.shape[0])


class RknnBackend:
    """板端：rknn-toolkit-lite2，INT8 模型，NHWC uint8 直接喂（量化在模型里做）。"""

    def __init__(self, model_path: str, imgsz: int = 640):
        from rknnlite.api import RKNNLite

        self.lite = RKNNLite()
        assert self.lite.load_rknn(model_path) == 0, "load_rknn 失败"
        assert self.lite.init_runtime(core_mask=RKNNLite.NPU_CORE_0_1_2) == 0, "init_runtime 失败"
        self.imgsz = imgsz

    def infer(self, bgr: np.ndarray) -> list[Box]:
        canvas, r, left, top = letterbox(bgr, self.imgsz)
        x = np.ascontiguousarray(canvas[:, :, ::-1])[None]       # NHWC RGB uint8
        outs = self.lite.inference(inputs=[x])
        return postprocess_yolo(merge_outputs(outs), r, left, top, bgr.shape[1], bgr.shape[0])


def postprocess_yolo(pred: np.ndarray, r: float, left: int, top: int, w: int, h: int,
                     conf: float = 0.35, iou: float = 0.45, max_det: int = 50) -> list[Box]:
    """YOLOv8/v11 输出 (1, 4+nc, N)，坐标在 letterbox 画布上 → 反算回原图。

    NMS 按类别分别做：不同类别的框重叠不应互相压制（原骨架写死 cls==0 是个真 bug）。
    """
    p = pred[0] if pred.ndim == 3 else pred
    if p.shape[0] < p.shape[1]:
        p = p.transpose(1, 0)                                    # (N, 4+nc)

    boxes_xywh, scores_all = p[:, :4], p[:, 4:]
    cls = scores_all.argmax(1)
    score = scores_all.max(1)
    keep = score > conf
    if not keep.any():
        return []
    boxes_xywh, score, cls = boxes_xywh[keep], score[keep], cls[keep]

    cx, cy, bw, bh = (boxes_xywh[:, i] for i in range(4))
    x1 = (cx - bw / 2 - left) / r
    y1 = (cy - bh / 2 - top) / r
    x2 = (cx + bw / 2 - left) / r
    y2 = (cy + bh / 2 - top) / r
    boxes = np.stack([x1, y1, x2, y2], 1)
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w - 1)
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h - 1)

    order = score.argsort()[::-1][:max_det * 3]
    boxes, score, cls = boxes[order], score[order], cls[order]

    out: list[Box] = []
    for i in range(len(boxes)):
        if not _suppressed(out, boxes[i], int(cls[i]), iou):
            out.append(Box(*boxes[i].tolist(), float(score[i]), int(cls[i])))
        if len(out) >= max_det:
            break
    return out


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / max(area_a + area_b - inter, 1e-9)


def _suppressed(kept: list[Box], box: np.ndarray, cls: int, thr: float) -> bool:
    """只在同类之间压制。"""
    for k in kept:
        if k.cls == cls and _iou(np.array([k.x1, k.y1, k.x2, k.y2]), box) > thr:
            return True
    return False
