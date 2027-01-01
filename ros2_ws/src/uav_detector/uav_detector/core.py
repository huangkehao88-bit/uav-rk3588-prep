#!/usr/bin/env python3
"""推理核心：预处理 / 后端 / 后处理。**故意不 import ROS**，方便脱开 ROS 单独测。

两个后端（onnx / rknn）共用同一套 letterbox 与 NMS，板子到了只换后端实例。

这是全仓唯一一份实现：仓库根的 `examples/detector_core.py` 只是转发到这里，
bench / check / onnx2rknn 等脚本通过它间接使用本文件。改逻辑只改这一处。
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
    """PC 端后端：同一套预处理/后处理，便于和 RKNN 对拍精度。

    **线程数是这个后端最大的坑**：onnxruntime 默认把 intra_op 线程数设成逻辑核数，
    在 20 逻辑核的机器上实测前向 58 ms，而 8 线程只要 29 ms——核开满反而退化，
    因为单个 640×640 的卷积层数据量不够喂满 20 个线程，多出来的线程全在抢内存带宽。
    所以这里默认自动取 `min(8, 物理并行度/2)`，也可以显式传 num_threads 覆盖。

    图优化必须显式开到 ORT_ENABLE_ALL：默认档位实测 52 ms，开满 34 ms。
    """

    def __init__(self, model_path: str, imgsz: int = 640, conf: float = 0.35,
                 iou: float = 0.45, num_threads: int = 0):
        import os

        import onnxruntime as ort

        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if num_threads <= 0:
            num_threads = min(8, max(1, (os.cpu_count() or 4) // 2))
        so.intra_op_num_threads = num_threads
        so.inter_op_num_threads = 1

        self.sess = ort.InferenceSession(model_path, so, providers=["CPUExecutionProvider"])
        self.name = self.sess.get_inputs()[0].name
        self.num_threads = num_threads
        self.imgsz = imgsz
        self.conf = conf
        self.iou = iou

    def infer(self, bgr: np.ndarray) -> list[Box]:
        canvas, r, left, top = letterbox(bgr, self.imgsz)
        x = canvas[:, :, ::-1].astype(np.float32) / 255.0        # BGR→RGB, /255
        x = x.transpose(2, 0, 1)[None]
        outs = self.sess.run(None, {self.name: x})               # (1, 4+nc, 8400) 或两个张量
        return postprocess_yolo(merge_outputs(outs), r, left, top, bgr.shape[1], bgr.shape[0],
                                self.conf, self.iou)


class RknnBackend:
    """板端：rknn-toolkit-lite2，INT8 模型，NHWC uint8 直接喂（量化在模型里做）。

    PC 上没有 rknnlite（那是板端的 C 运行时），会自动回退到 rknn-toolkit2 的模拟器
    （`rknn.api.RKNN`）。两者接口几乎一致，差别是 NPU 核数配置只在 lite 上有。
    这样同一份评测脚本在 PC 和板子上跑的是同一个类，不会出现"PC 测的是一套、板端跑的是另一套"。
    注意模拟器速度不代表板端速度，只用来验证精度和链路。
    """

    def __init__(self, model_path: str, imgsz: int = 640, conf: float = 0.35, iou: float = 0.45):
        self.runtime = "lite"
        try:
            from rknnlite.api import RKNNLite

            self.lite = RKNNLite()
            assert self.lite.load_rknn(model_path) == 0, "load_rknn 失败"
            assert self.lite.init_runtime(core_mask=RKNNLite.NPU_CORE_0_1_2) == 0, "init_runtime 失败"
        except ImportError:
            from rknn.api import RKNN

            self.runtime = "sim"
            self.lite = RKNN(verbose=False)
            assert self.lite.load_rknn(model_path) == 0, "load_rknn 失败"
            assert self.lite.init_runtime() == 0, "init_runtime 失败"
        self.imgsz = imgsz
        self.conf = conf
        self.iou = iou

    def infer(self, bgr: np.ndarray) -> list[Box]:
        canvas, r, left, top = letterbox(bgr, self.imgsz)
        x = np.ascontiguousarray(canvas[:, :, ::-1])[None]       # NHWC RGB uint8
        outs = self.lite.inference(inputs=[x])
        return postprocess_yolo(merge_outputs(outs), r, left, top, bgr.shape[1], bgr.shape[0],
                                self.conf, self.iou)


def grid_windows(w: int, h: int, nx: int, ny: int, overlap: float = 0.2):
    """把 w×h 均匀铺成 nx×ny 个带重叠的窗口，保证完全覆盖整幅图。"""
    ww = int(round(w / (nx - overlap * (nx - 1))))
    wh = int(round(h / (ny - overlap * (ny - 1))))
    xs = [int(round(x)) for x in np.linspace(0, max(w - ww, 0), nx)]
    ys = [int(round(y)) for y in np.linspace(0, max(h - wh, 0), ny)]
    return [(x, y, min(x + ww, w), min(y + wh, h)) for y in ys for x in xs]


def _merge_cross_window(found: list[Box], iou: float) -> list[Box]:
    """跨窗口 NMS：同一个目标常在两个窗口的重叠区各被检测一次，必须合并。"""
    if not found:
        return []
    found = sorted(found, key=lambda b: b.score, reverse=True)
    out: list[Box] = []
    for b in found:
        arr = np.array([b.x1, b.y1, b.x2, b.y2])
        if not any(k.cls == b.cls and _iou(np.array([k.x1, k.y1, k.x2, k.y2]), arr) > iou
                   for k in out):
            out.append(b)
    return out


class TiledBackend:
    """切片推理：把大图切成 nx×ny 个带重叠的窗口，各自缩放到 imgsz 再推理，最后合并。

    为什么无人机非做这件事：整张 1280×720 压到 640 后，50 px 的车只剩 25 px、20 px 的人
    只剩 10 px，低于网络的有效感受野能分辨的下限——换更大的模型也救不回来（模型不是分辨率）。
    切片让每个窗口单独放大到 640，等效把目标像素翻倍，代价是 N 倍推理耗时。
    工程上这就是 SAHI / 大图切片推理，是航拍检测的标配手段，不是取巧。

    合并必须跨窗口做：同一个目标常在两个窗口的重叠区各被检测一次。
    """

    def __init__(self, backend, nx: int = 2, ny: int = 2, overlap: float = 0.2,
                 conf: float = 0.35, iou: float = 0.45):
        self.backend = backend
        self.nx, self.ny, self.overlap = nx, ny, overlap
        self.conf, self.iou = conf, iou

    def windows(self, w: int, h: int):
        return grid_windows(w, h, self.nx, self.ny, self.overlap)

    def infer(self, bgr: np.ndarray) -> list[Box]:
        h, w = bgr.shape[:2]
        found: list[Box] = []
        for x0, y0, x1, y1 in self.windows(w, h):
            for b in self.backend.infer(bgr[y0:y1, x0:x1]):
                found.append(Box(b.x1 + x0, b.y1 + y0, b.x2 + x0, b.y2 + y0, b.score, b.cls))
        return _merge_cross_window(found, self.iou)


class TiledVerifyBackend:
    """整图先跑一遍，只对「看起来漏了」的格子二次切片。

    动机来自实测：2×2 切片召回 +27 个点，但耗时 ×4.2，板端会把 30 FPS 打到 7 FPS。
    而大部分格子（天空、地面、纯背景）根本不需要第二遍。所以：

      1. 整图推理一次（便宜）；
      2. 把图分成 nx×ny 个格子，逐格算「已被整图结果覆盖的面积比」；
      3. 覆盖比 < min_cover 的格子（含空白格）才 crop 出来放大重跑；
      4. 整图结果 + 补跑结果一起做跨窗口 NMS。

    代价从 4.2× 降到 1 + (补跑格数 / nx·ny) × 4.2×，实测补跑比例是关键指标
    （`tiles_last` 每次推理后更新，节点会把它打出来）。
    风险也要说清楚：整图已经检出大目标、但漏了小目标的格子，覆盖比可能仍然很高 →
    这类格子不会被补跑。所以 `min_cover` 要调，而且它救不了「框大且密」的场景。
    """

    def __init__(self, backend, nx: int = 2, ny: int = 2, overlap: float = 0.2,
                 conf: float = 0.25, iou: float = 0.45, min_cover: float = 0.5):
        self.backend = backend
        self.nx, self.ny = nx, ny
        self.overlap, self.conf, self.iou = overlap, conf, iou
        self.min_cover = min_cover
        self.tiles_last = 0          # 上一帧实际补跑的格子数
        self.planned_last = 0        # 格子总数

    def infer(self, bgr: np.ndarray) -> list[Box]:
        h, w = bgr.shape[:2]
        base = self.backend.infer(bgr)
        wins = grid_windows(w, h, self.nx, self.ny, self.overlap)
        self.planned_last = len(wins)

        need: list[tuple[int, int, int, int]] = []
        for x0, y0, x1, y1 in wins:
            area = max((x1 - x0) * (y1 - y0), 1)
            covered = 0.0
            for b in base:
                cx, cy = (b.x1 + b.x2) / 2, (b.y1 + b.y2) / 2
                if not (x0 <= cx < x1 and y0 <= cy < y1):
                    continue
                # 只用落在本格里的那部分框面积，避免一个跨格大框把整格算成"已覆盖"
                ix = max(0.0, min(b.x2, x1) - max(b.x1, x0))
                iy = max(0.0, min(b.y2, y1) - max(b.y1, y0))
                covered += ix * iy
            if covered / area < self.min_cover:
                need.append((x0, y0, x1, y1))

        self.tiles_last = len(need)
        if not need:
            return base

        found = list(base)
        for x0, y0, x1, y1 in need:
            for b in self.backend.infer(bgr[y0:y1, x0:x1]):
                found.append(Box(b.x1 + x0, b.y1 + y0, b.x2 + x0, b.y2 + y0, b.score, b.cls))
        return _merge_cross_window(found, self.iou)


def postprocess_yolo(pred: np.ndarray, r: float, left: int, top: int, w: int, h: int,
                     conf: float = 0.35, iou: float = 0.45, max_det: int = 300) -> list[Box]:
    """YOLOv8/v11 输出 (1, 4+nc, N)，坐标在 letterbox 画布上 → 反算回原图。

    NMS 按类别分别做：不同类别的框重叠不应互相压制（原骨架写死 cls==0 是个真 bug）。

    max_det 默认 300，不是 50。50 是 COCO 那种"每图几个目标"的场景下的习惯值，
    在 VisDrone 这种单图 67.9 个目标、最多 317 个的航拍图上会直接砍掉一半以上检出。
    实测：8 张图 max_det=50 出 325 框，放到 300 出 511 框（+57%），
    再放到 1000 还是 511 —— 300 就够，不用更大。
    代价是 NMS 里候选数变多（下面 order 取 max_det*3），但提前 break 让实际开销可控。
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
