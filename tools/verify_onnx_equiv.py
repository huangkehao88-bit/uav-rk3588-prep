#!/usr/bin/env python3
"""验证 OnnxBackend 改线程配置前后，输出张量与检测结果完全一致。

换执行配置只应影响速度，不能影响数值。差一点都算改错。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent.parent
MODEL = str(ROOT / "models" / "yolo11n_640.onnx")


def load_core():
    p = ROOT / "ros2_ws" / "src" / "uav_detector" / "uav_detector" / "core.py"
    spec = importlib.util.spec_from_file_location("uav_core", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["uav_core"] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    core = load_core()

    # 旧配置：完全不传 SessionOptions（改造前的行为）
    s_old = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    # 新配置：和改后 core.OnnxBackend 一样
    so = ort.SessionOptions()
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.intra_op_num_threads = 8
    so.inter_op_num_threads = 1
    s_new = ort.InferenceSession(MODEL, so, providers=["CPUExecutionProvider"])

    files = sorted(Path("D:/datasets/visdrone_yolo/images/val").glob("*.jpg"))[:12]
    print(f"对比 {len(files)} 张图")

    max_diff = 0.0
    n_mismatch = 0
    box_tot = 0
    for f in files:
        im = cv2.imread(str(f))
        canvas, r, left, top = core.letterbox(im, 640)
        x = (canvas[:, :, ::-1].astype(np.float32) / 255.0).transpose(2, 0, 1)[None]

        o1 = s_old.run(None, {"images": x})[0]
        o2 = s_new.run(None, {"images": x})[0]
        d = float(np.abs(o1 - o2).max())
        max_diff = max(max_diff, d)

        b1 = core.postprocess_yolo(o1, r, left, top, im.shape[1], im.shape[0], 0.35, 0.45)
        b2 = core.postprocess_yolo(o2, r, left, top, im.shape[1], im.shape[0], 0.35, 0.45)
        box_tot += len(b1)

        same = len(b1) == len(b2) and all(
            abs(a.x1 - c.x1) < 1e-4 and abs(a.y1 - c.y1) < 1e-4
            and abs(a.x2 - c.x2) < 1e-4 and abs(a.y2 - c.y2) < 1e-4
            and a.cls == c.cls for a, c in zip(b1, b2))
        if not same:
            n_mismatch += 1
            print(f"  [不一致] {f.name}: 框数 {len(b1)} vs {len(b2)}")

    print()
    print(f"输出张量最大绝对差 : {max_diff:.3e}")
    print(f"检测结果不一致的图 : {n_mismatch} / {len(files)}")
    print(f"总检出框数         : {box_tot}")
    print()
    if max_diff < 1e-5 and n_mismatch == 0:
        print("结论：数值完全等价，改配置只影响速度，可以安全提交")
    else:
        print("结论：有差异，需要检查")


if __name__ == "__main__":
    main()
