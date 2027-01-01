#!/usr/bin/env python3
"""查 ONNX 模型形状与 onnxruntime 线程配置对前向耗时的影响。

动机：直觉上「换轻量运行时应该更快」，实测反而慢 42%。
要么是模型是动态 shape 导致无法充分优化，要么是线程数没配好。
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent.parent
MODEL = str(ROOT / "models" / "yolo11n_640.onnx")


def bench(sess, x, warmup=8, n=40):
    name = sess.get_inputs()[0].name
    for _ in range(warmup):
        sess.run(None, {name: x})
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        sess.run(None, {name: x})
        ts.append((time.perf_counter() - t) * 1000)
    a = np.array(ts)
    return a.mean(), float(np.percentile(a, 50))


def main():
    print("=== 模型输入输出 ===")
    s0 = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    for i in s0.get_inputs():
        print(f"  in   {i.name:<14} shape={i.shape}  type={i.type}")
    for o in s0.get_outputs():
        print(f"  out  {o.name:<14} shape={o.shape}  type={o.type}")
    print()

    # 造一个固定输入
    img = cv2.imread(str(sorted(Path("D:/datasets/visdrone_yolo/images/val").glob("*.jpg"))[0]))
    c = cv2.resize(img, (640, 640))
    x = (c[:, :, ::-1].astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
    print(f"输入张量 {x.shape} {x.dtype}")
    print()

    print("=== 不同线程配置（CPUExecutionProvider） ===")
    print(f"  本机逻辑核 {__import__('os').cpu_count()}，torch 可用线程见下")
    for n_intra in [0, 1, 2, 4, 8, 20]:
        so = ort.SessionOptions()
        so.intra_op_num_threads = n_intra
        so.inter_op_num_threads = 1
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess = ort.InferenceSession(MODEL, so, providers=["CPUExecutionProvider"])
        m, p = bench(sess, x)
        note = "（默认）" if n_intra == 0 else ""
        print(f"  intra_op={n_intra:<3} mean {m:>7.2f}  p50 {p:>7.2f} ms {note}")
    print()

    print("=== 开/关图优化 ===")
    for lvl in [ort.GraphOptimizationLevel.ORT_DISABLE_ALL,
                ort.GraphOptimizationLevel.ORT_ENABLE_BASIC,
                ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
                ort.GraphOptimizationLevel.ORT_ENABLE_ALL]:
        so = ort.SessionOptions()
        so.graph_optimization_level = lvl
        sess = ort.InferenceSession(MODEL, so, providers=["CPUExecutionProvider"])
        m, p = bench(sess, x)
        print(f"  {str(lvl):<48} mean {m:>7.2f}  p50 {p:>7.2f} ms")


if __name__ == "__main__":
    main()
