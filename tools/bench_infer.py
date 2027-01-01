#!/usr/bin/env python3
"""对比三种推理后端在同一批图上的单帧耗时，拆出「网络前向」与「后处理」的比例。

    python tools/bench_infer.py --n 60

为什么必须拆后处理：换成 ONNX 后网络前向本身就是固定成本，
如果后处理（letterbox + NMS）占比高，那优化方向就不是换后端而是向量化 NMS。
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_core():
    """core.py 在 ros2_ws 里且有包结构，直接按路径加载，避免 import 链带进 rclpy。"""
    p = ROOT / "ros2_ws" / "src" / "uav_detector" / "uav_detector" / "core.py"
    spec = importlib.util.spec_from_file_location("uav_core", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["uav_core"] = mod       # dataclass 要靠 cls.__module__ 反查，必须先注册
    spec.loader.exec_module(mod)
    return mod


def pct(a, q):
    return float(np.percentile(np.array(a, dtype=np.float64), q))


def stats(name, times):
    a = np.array(times, dtype=np.float64)
    print(f"  {name:<26} mean {a.mean():>7.2f}  p50 {pct(a,50):>7.2f}  "
          f"p95 {pct(a,95):>7.2f}  max {a.max():>7.2f} ms")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60, help="测多少帧")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--warmup", type=int, default=8)
    ap.add_argument("--onnx", default="models/yolo11n_640.onnx")
    ap.add_argument("--pt", default="yolo11n.pt")
    ap.add_argument("--json", default="", help="把汇总结果写成 json，便于和其他轮次对比")
    args = ap.parse_args()

    src = Path("D:/datasets/visdrone_yolo/images/val")
    files = sorted(src.glob("*.jpg"))[: args.n]
    if not files:
        raise SystemExit(f"没找到图：{src}")
    imgs = [cv2.imread(str(f)) for f in files]
    imgs = [im for im in imgs if im is not None]
    print(f"测试图 {len(imgs)} 张，尺寸 {imgs[0].shape[1]}x{imgs[0].shape[0]}")
    print()

    core = load_core()
    results = {}

    # ---------------- 1. ONNX 后端，拆前向与后处理 ----------------
    print("[1] ONNX (core.OnnxBackend) —— 拆开前向 vs 后处理")
    be = core.OnnxBackend(str(ROOT / args.onnx), args.imgsz, args.conf, 0.45)
    for im in imgs[: args.warmup]:
        be.infer(im)

    fwd, post, nbox = [], [], []
    for im in imgs:
        canvas, r, left, top = core.letterbox(im, args.imgsz)
        x = canvas[:, :, ::-1].astype(np.float32) / 255.0
        x = x.transpose(2, 0, 1)[None]

        t = time.perf_counter()
        outs = be.sess.run(None, {be.name: x})
        fwd.append((time.perf_counter() - t) * 1000)

        merged = core.merge_outputs(outs)
        t = time.perf_counter()
        boxes = core.postprocess_yolo(merged, r, left, top, im.shape[1], im.shape[0],
                                      args.conf, 0.45)
        post.append((time.perf_counter() - t) * 1000)
        nbox.append(len(boxes))

    stats("前向 sess.run", fwd)
    stats("后处理 letterbox+NMS", post)
    stats("合计", [a + b for a, b in zip(fwd, post)])
    print(f"  平均每帧 {np.mean(nbox):.1f} 框（实测框数决定 NMS 成本）")
    results["onnx_fwd"] = fwd
    results["onnx_post"] = post
    print()

    # ---------------- 2. ultralytics CPU ----------------
    print("[2] ultralytics (CPU)")
    from ultralytics import YOLO

    m = YOLO(str(ROOT / args.pt))
    for im in imgs[: args.warmup]:
        m.predict(im, imgsz=args.imgsz, conf=args.conf, device="cpu", verbose=False)
    t_cpu = []
    for im in imgs:
        t = time.perf_counter()
        m.predict(im, imgsz=args.imgsz, conf=args.conf, device="cpu", verbose=False)
        t_cpu.append((time.perf_counter() - t) * 1000)
    stats("ultralytics CPU", t_cpu)
    results["ultra_cpu"] = t_cpu
    print()

    # ---------------- 3. ultralytics GPU ----------------
    print("[3] ultralytics (GPU)")
    try:
        for im in imgs[: args.warmup]:
            m.predict(im, imgsz=args.imgsz, conf=args.conf, device=0, verbose=False)
        t_gpu = []
        for im in imgs:
            t = time.perf_counter()
            m.predict(im, imgsz=args.imgsz, conf=args.conf, device=0, verbose=False)
            t_gpu.append((time.perf_counter() - t) * 1000)
        stats("ultralytics GPU (含传输)", t_gpu)
        results["ultra_gpu"] = t_gpu
    except Exception as e:
        print(f"  GPU 不可用：{e}")
    print()

    # ---------------- 汇总 ----------------
    print("=" * 62)
    print("结论")
    print("=" * 62)
    if "onnx_fwd" in results:
        f, p = np.mean(results["onnx_fwd"]), np.mean(results["onnx_post"])
        print(f"ONNX 里后处理占 {p/(f+p)*100:.1f}%（前向 {f:.2f} + 后处理 {p:.2f}）")
        if p > f * 0.25:
            print("→ 后处理占比高，优化重点应是向量化 NMS，而不是继续换后端")
        else:
            print("→ 前向是主要成本，后处理优化收益有限")
    if "ultra_cpu" in results and "onnx_fwd" in results:
        u = np.mean(results["ultra_cpu"])
        o = np.mean(results["onnx_fwd"]) + np.mean(results["onnx_post"])
        print(f"ultralytics CPU {u:.2f} ms → ONNX {o:.2f} ms，提速 {u/o:.2f}×")

    if args.json:
        import json
        from datetime import datetime

        def summ(v):
            a = np.array(v, dtype=np.float64)
            return {"mean": round(float(a.mean()), 2), "p50": round(pct(a, 50), 2),
                    "p95": round(pct(a, 95), 2), "max": round(float(a.max()), 2)}

        payload = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "n_frames": len(imgs),
            "imgsz": args.imgsz,
            "conf": args.conf,
            "onnx_model": args.onnx,
            "note": "onnx 后端已开 ORT_ENABLE_ALL + intra_op 线程自适应（min(8, 核数/2)）",
            "stages": {k: summ(v) for k, v in results.items()},
        }
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n结果已写：{p}")


if __name__ == "__main__":
    main()
