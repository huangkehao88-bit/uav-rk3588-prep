#!/usr/bin/env python3
"""推理后端：可插拔，接口统一为 `infer(bgr) -> list[Box]`。

三个实现，用途不同，不要混用：

| 后端        | 速度           | 用在哪                                       |
|-------------|----------------|----------------------------------------------|
| Ultralytics | 最快（GPU 17ms）| 调参、看效果、快速验证想法                   |
| Onnx        | 和 ultralytics 持平 | **精度与链路基线**，和 RKNN 同一套前后处理 |
| Rknn        | 板端 NPU       | 上板后                                        |

为什么明明不更快还要加 Onnx 后端：
ultralytics 内部有自己的一套预处理（resize 方式、padding 值、归一化顺序）和
后处理（NMS 实现、类别处理），这些和 rknn 里跑的不是一份代码。
如果 PC 端拿 ultralytics 调 conf/iou、算召回，上板换成 rknn，两边数字对不上时
根本分不清是「量化掉点」还是「前后处理不一致」。
Onnx 后端走的是 core.py 里同一份 letterbox + postprocess_yolo，
上板时只把网络前向换掉、其余一行不改，所以它给出的才是可信基线。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np

from .types import Box

ROOT = Path(__file__).resolve().parent.parent
_CORE_PATH = ROOT / "ros2_ws" / "src" / "uav_detector" / "uav_detector" / "core.py"


def load_core():
    """按路径加载 core.py。

    不能直接 `from uav_detector.core import ...`：那要求 ros2_ws 已经 colcon build
    并把 install 目录加进 PYTHONPATH。pipeline 要能在裸 Windows 环境直接跑，
    所以这里绕开 ROS 的包结构。core.py 本身不 import rclpy，安全。
    """
    if "uav_core" in sys.modules:
        return sys.modules["uav_core"]
    spec = importlib.util.spec_from_file_location("uav_core", _CORE_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["uav_core"] = mod        # dataclass 要靠 cls.__module__ 反查
    spec.loader.exec_module(mod)
    return mod


def _to_boxes(raw) -> list[Box]:
    """core.Box → pipeline.Box。字段顺序一致，直接搬。"""
    return [Box(float(b.x1), float(b.y1), float(b.x2), float(b.y2), float(b.score), int(b.cls))
            for b in raw]


class UltralyticsInfer:
    """ultralytics 直推。作为「软件基线」，也是调参时最省事的那个。

    上板后换成 OnnxInfer / RknnInfer，接口一致：infer(bgr) -> list[Box]
    """

    def __init__(self, model: str, conf: float = 0.35, iou: float = 0.45,
                 imgsz: int = 640, device: int | str = 0):
        from ultralytics import YOLO
        self.model = YOLO(model)
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz
        self.device = device

    def infer(self, bgr: np.ndarray) -> list[Box]:
        r = self.model.predict(
            bgr, imgsz=self.imgsz, conf=self.conf, iou=self.iou,
            device=self.device, verbose=False, max_det=300,
        )[0]
        if r.boxes is None or len(r.boxes) == 0:
            return []
        xyxy = r.boxes.xyxy.cpu().numpy()
        cf = r.boxes.conf.cpu().numpy()
        cl = r.boxes.cls.cpu().numpy().astype(int)
        return [Box(float(x1), float(y1), float(x2), float(y2), float(c), int(k))
                for (x1, y1, x2, y2), c, k in zip(xyxy, cf, cl)]


class OnnxInfer:
    """走 core.py 的 letterbox + postprocess_yolo，与 RKNN 后端共用同一套前后处理。

    速度不占优（和 ultralytics 持平），换它换的是「可比性」不是「速度」。
    线程数与图优化在 core.OnnxBackend 里已经调好，这里不重复设置。
    """

    def __init__(self, model: str, conf: float = 0.35, iou: float = 0.45,
                 imgsz: int = 640, num_threads: int = 0):
        core = load_core()
        self.backend = core.OnnxBackend(str(model), imgsz, conf, iou, num_threads)
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz

    def infer(self, bgr: np.ndarray) -> list[Box]:
        return _to_boxes(self.backend.infer(bgr))


class RknnInfer:
    """板端 NPU。硬件没到之前，这里会退到 rknn-toolkit2 的模拟器。

    模拟器速度不代表板端速度，只用来验证精度和链路。板端真实数字等硬件到位再填。
    """

    def __init__(self, model: str, conf: float = 0.35, iou: float = 0.45, imgsz: int = 640):
        core = load_core()
        self.backend = core.RknnBackend(str(model), imgsz, conf, iou)
        self.runtime = self.backend.runtime        # "lite"（板端）或 "sim"（模拟器）
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz

    def infer(self, bgr: np.ndarray) -> list[Box]:
        return _to_boxes(self.backend.infer(bgr))


def build_infer(kind: str, model: str, conf: float, iou: float,
                imgsz: int = 640, device: int | str = 0):
    """按名字建后端，`--infer` 参数对应这里。

    不传 model 后缀去猜：.onnx 既可能是 Onnx 也可能想用 ultralytics 加载，
    显式指定后端比猜可靠。
    """
    k = kind.lower()
    if k in ("ultralytics", "auto", "pt"):
        return UltralyticsInfer(model, conf, iou, imgsz, device)
    if k == "onnx":
        return OnnxInfer(model, conf, iou, imgsz)
    if k == "rknn":
        return RknnInfer(model, conf, iou, imgsz)
    raise SystemExit(f"未知后端 {kind!r}，可选：ultralytics / onnx / rknn")
