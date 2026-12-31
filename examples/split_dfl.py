#!/usr/bin/env python3
"""把 DFL（Distribution Focal Loss 解码头）从 ONNX 里拆出来，换成 numpy 实现。

为什么值得做：`examples/ort_profile.py` 在这台机器上量到 CPU 侧最慢的单个节点就是
`/model.23/dfl/Transpose_1`（11.5 ms，占单帧 33 ms 的三分之一）。DFL 本身是
「Softmax + 加权求和」，在 CPU 上被两个 Transpose 拖死，在 NPU 上 Softmax 也是低效算子——
把它挪到后处理里，模型只吐 64 通道的原始分布，解码交给 numpy/C++ 都很便宜。

做法：用 `onnx.utils.extract_model` 直接截取子图，输出两个中间张量
（`/model.23/Concat_output_0` 64 通道原始分布 + `/model.23/Sigmoid_output_0` 80 类分数），
DFL 之后那一堆 Shape/Slice/Concat/Div 节点全部不进模型。

    python split_dfl.py --src yolo11n_640_split.onnx --dst yolo11n_640_dflfree.onnx
    python split_dfl.py --src ... --dst ... --check bus.jpg    # 与原生输出对拍
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np
import onnx

STRIDES = (8, 16, 32)
REG_MAX = 16
BOX_RAW = "/model.23/Concat_output_0"     # (1,64,8400) 未解 DFL 的原始分布
CLS_OUT = "/model.23/Sigmoid_output_0"    # (1,80,8400) 已 sigmoid


def strip_dfl(src: Path, dst: Path) -> tuple[str, str]:
    m = onnx.load(str(src))
    avail = set()
    for n in m.graph.node:
        avail.update(n.output)
    for t in (BOX_RAW, CLS_OUT):
        if t not in avail:
            raise RuntimeError(f"图里没有 {t}，模型结构可能变了")
    inputs = [i.name for i in m.graph.input]
    onnx.utils.extract_model(str(src), str(dst), inputs, [BOX_RAW, CLS_OUT])
    return BOX_RAW, CLS_OUT


def dfl_decode(raw: np.ndarray, imgsz: int = 640) -> np.ndarray:
    """(1,64,N) → (N,4) 的 cx,cy,w,h（letterbox 画布坐标）。

    注意：模型里 dist2bbox 之后还有一步 `× stride`，所以每个尺度的 ltrb 也要乘自己的 stride，
    anchor 中心点同理。搞漏这一步，框会整体缩小 8~32 倍（对拍偏差几百 px 就是这么来的）。
    """
    raw = raw[0] if raw.ndim == 3 else raw
    n = raw.shape[1]
    p = raw.reshape(4, REG_MAX, n).astype(np.float32)
    p = np.exp(p - p.max(axis=1, keepdims=True))
    p /= p.sum(axis=1, keepdims=True)
    dist = (p * np.arange(REG_MAX, dtype=np.float32)[None, :, None]).sum(axis=1)   # (4,N) ltrb，格子单位

    out = np.zeros((n, 4), dtype=np.float32)
    off = 0
    for s in STRIDES:                       # 拼接顺序 p3(80×80) → p4(40×40) → p5(20×20)
        g = imgsz // s
        m = min(g * g, n - off)
        if m <= 0:
            break
        ys, xs = np.meshgrid(np.arange(g), np.arange(g), indexing="ij")
        ap = (np.stack([xs, ys], -1).reshape(-1, 2)[:m].astype(np.float32) + 0.5) * s
        dd = dist[:, off:off + m] * s       # ← 关键：距离同样要乘 stride
        x1y1, x2y2 = ap - dd[:2].T, ap + dd[2:].T
        out[off:off + m] = np.concatenate([(x1y1 + x2y2) / 2, x2y2 - x1y1], 1)
        off += m
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--check", default=None, help="一张图，跑原生 vs 拆 DFL 的对拍")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--iters", type=int, default=20)
    args = ap.parse_args()

    box_raw, cls_out = strip_dfl(Path(args.src), Path(args.dst))
    print(f"截取到 {box_raw} + {cls_out} → {args.dst}")

    import onnxruntime as ort

    s0 = ort.InferenceSession(args.src, providers=["CPUExecutionProvider"])
    s1 = ort.InferenceSession(args.dst, providers=["CPUExecutionProvider"])
    x = np.random.rand(1, 3, args.imgsz, args.imgsz).astype(np.float32)
    for _ in range(3):
        s0.run(None, {s0.get_inputs()[0].name: x})
        s1.run(None, {s1.get_inputs()[0].name: x})

    t0 = time.perf_counter()
    for _ in range(args.iters):
        s0.run(None, {s0.get_inputs()[0].name: x})
    t_old = (time.perf_counter() - t0) / args.iters * 1000

    t0 = time.perf_counter()
    for _ in range(args.iters):
        outs = s1.run(None, {s1.get_inputs()[0].name: x})
    t_new = (time.perf_counter() - t0) / args.iters * 1000

    t0 = time.perf_counter()
    for _ in range(args.iters):
        dfl_decode(outs[0], args.imgsz)
    t_dec = (time.perf_counter() - t0) / args.iters * 1000

    print(f"\n原生（含 DFL）      {t_old:6.2f} ms")
    print(f"拆 DFL 的模型       {t_new:6.2f} ms")
    print(f"numpy 解码 DFL      {t_dec:6.2f} ms")
    print(f"合计                {t_new + t_dec:6.2f} ms   净收益 {(t_old - t_new - t_dec) / t_old * 100:+.1f}%")

    if args.check:
        bgr = cv2.imread(args.check)
        if bgr is None:
            raise SystemExit(f"读不到图：{args.check}")
        canvas, _, _, _ = _letterbox(bgr, args.imgsz)
        xin = np.ascontiguousarray(canvas[:, :, ::-1].transpose(2, 0, 1))[None].astype(np.float32) / 255.0

        o0 = s0.run(None, {s0.get_inputs()[0].name: xin})
        o1 = s1.run(None, {s1.get_inputs()[0].name: xin})
        a = o0[0][0].T                                  # (N,4) cx,cy,w,h
        b = dfl_decode(o1[0], args.imgsz)
        print(f"\n对拍 {Path(args.check).name}")
        print(f"  框坐标最大偏差 {np.abs(a - b).max():.5f} px（画布坐标）")
        print(f"  分类分支最大偏差 {np.abs(o0[1] - o1[1]).max():.2e}")
        idx = list(range(0, a.shape[0], 131))
        ious = [_iou_xywh(a[i], b[i]) for i in idx]
        keep = np.abs(a[idx][:, 2:]).max(1) > 1.0        # 只比有面积的框
        print(f"  抽样 IoU 均值 {np.mean(np.array(ious)[keep]):.5f}（{int(keep.sum())} 个框）")


def _letterbox(bgr: np.ndarray, imgsz: int):
    h, w = bgr.shape[:2]
    r = min(imgsz / h, imgsz / w)
    nh, nw = int(round(h * r)), int(round(w * r))
    canvas = np.full((imgsz, imgsz, 3), 114, dtype=np.uint8)
    top, left = (imgsz - nh) // 2, (imgsz - nw) // 2
    canvas[top:top + nh, left:left + nw] = cv2.resize(bgr, (nw, nh))
    return canvas, r, left, top


def _iou_xywh(a: np.ndarray, b: np.ndarray) -> float:
    ax1, ay1, ax2, ay2 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1, bx2, by2 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    ih = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    ua = a[2] * a[3] + b[2] * b[3] - inter
    return inter / ua if ua > 0 else 0.0


if __name__ == "__main__":
    main()
