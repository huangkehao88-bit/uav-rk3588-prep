"""UAV 视觉流水线。

分层的目的：**每一段都能换实现、都能单独计时**。

    Capture → Preprocess → Infer → Track → Predict → Draw → Sink

现在（无板）：视频/图片源 + CPU letterbox + ONNX/ultralytics + CPU 画框
上板之后：   V4L2     + RGA 缩放      + RKNN 三核        + RGA 画框 + VPU 编码

换的只是各段的实现类，`run.py` 的主循环一个字不用改，
所以「软件版 vs 硬件版」的加速比可以直接测出来。
"""

__version__ = "0.1.0"
