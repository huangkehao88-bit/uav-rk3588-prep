"""流水线各阶段共用的数据结构。

设计原则：图像本身只在阶段间传引用，不复制。上板后换成 DMA-BUF fd 时，
只要把 `Frame.image` 换成 fd 包装对象，其余代码不用动。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class Box:
    """一个检测框，坐标是原图像素。"""
    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    cls: int
    track_id: int = -1          # 跟踪阶段填，-1 表示未关联

    @property
    def w(self) -> float:
        return self.x2 - self.x1

    @property
    def h(self) -> float:
        return self.y2 - self.y1

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2

    @property
    def area(self) -> float:
        return max(0.0, self.w) * max(0.0, self.h)

    def to_xywh(self) -> np.ndarray:
        return np.array([self.cx, self.cy, self.w, self.h], dtype=np.float32)

    @staticmethod
    def from_xywh(cx, cy, w, h, score=0.0, cls=0, track_id=-1) -> "Box":
        return Box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, score, cls, track_id)


@dataclass
class Frame:
    """流水线里流动的一帧。"""
    index: int
    ts: float                    # 采集时间戳（秒，单调递增）
    image: Any                   # BGR ndarray；上板后可换成 DMA-BUF 包装
    meta: dict = field(default_factory=dict)


@dataclass
class Track:
    """一条轨迹。跟踪阶段产出，预测阶段填 `predicted`。"""
    track_id: int
    cls: int
    box: Box
    age: int = 0                 # 存活帧数
    hits: int = 1                # 累计命中次数
    time_since_update: int = 0   # 距上次观测过了几帧
    history: list = field(default_factory=list)    # 历史中心点 [(cx, cy), ...]
    predicted: tuple | None = None                 # 下一帧预测中心 (cx, cy)


def iou(a: Box, b: Box) -> float:
    """两个框的交并比。"""
    ix1, iy1 = max(a.x1, b.x1), max(a.y1, b.y1)
    ix2, iy2 = min(a.x2, b.x2), min(a.y2, b.y2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    union = a.area + b.area - inter
    return inter / union if union > 0 else 0.0


def iou_matrix(tracks: list[Track], dets: list[Box]) -> np.ndarray:
    """轨迹（用其当前框）与检测的 IoU 矩阵，形状 (len(tracks), len(dets))。"""
    m = np.zeros((len(tracks), len(dets)), dtype=np.float32)
    for i, t in enumerate(tracks):
        for j, d in enumerate(dets):
            m[i, j] = iou(t.box, d)
    return m
