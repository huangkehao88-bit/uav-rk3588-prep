"""无人机目标检测包。

`core.py` 是唯一一份推理实现（不 import ROS），`detector_node.py` 只是 ROS 外壳。
仓库根的 `examples/detector_core.py` 是个转发垫片，指回本文件——改代码只改这里。
"""

__all__ = ["core", "detector_node"]
