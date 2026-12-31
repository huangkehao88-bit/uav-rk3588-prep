#!/usr/bin/env python3
"""转发垫片：真正的推理实现是 `ros2_ws/src/uav_detector/uav_detector/core.py`。

保留这个文件名是因为仓库里的脚本（bench_matrix / onnx2rknn / check_detector）
都从同目录 import detector_core；把实现收到 ROS 包里以后，用一个垫片指过去，
就不会出现「两份代码改了一份忘了另一份」。
"""
from __future__ import annotations

import sys
from pathlib import Path

_PKG_SRC = Path(__file__).resolve().parents[1] / "ros2_ws" / "src" / "uav_detector"
if str(_PKG_SRC) not in sys.path:
    sys.path.insert(0, str(_PKG_SRC))

# 显式列名而不是 import *：下划线开头的 _iou / _suppressed 也要能拿到
from uav_detector.core import (  # noqa: E402,F401
    Box,
    OnnxBackend,
    RknnBackend,
    TiledBackend,
    TiledVerifyBackend,
    _iou,
    _suppressed,
    grid_windows,
    letterbox,
    merge_outputs,
    postprocess_yolo,
)
