#!/usr/bin/env python3
"""调试入口：不 colcon build 也能直接跑原始节点实现（实现只在 ros2_ws 的包里一份）。

    python3 ros2_detector_node.py --ros-args \
        -p backend:=onnx -p model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx

正式启动用包（带参数文件、launch、tile 选项）：
    ros2 launch uav_detector detect.launch.py model_path:=... backend:=rknn tile:=2
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2_ws" / "src"))

from uav_detector.detector_node import main  # noqa: E402

if __name__ == "__main__":
    main()
