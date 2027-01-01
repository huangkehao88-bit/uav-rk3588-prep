#!/usr/bin/env python3
"""量切片推理的真实耗时代价：同一批图分别跑 1x1 / 2x2 / 3x3，报 ms/帧。

为什么不能直接拿 4× / 9× 推算：窗口变多，letterbox 缩放次数、跨窗口合并、
以及 CPU 缓存命中都跟着变。上板前必须知道 2x2 到底贵几倍 —— RK3588 上
20 FPS 掉到 5 FPS 就是"能不能实时"的分界。

    python3 examples/bench_tile.py --model ~/Projects/smoke_rknn/yolo11n_640_split.onnx \\
        --test ~/datasets/visdrone/VisDrone2019-DET-val/images --n 20 \\
        --out ~/Projects/smoke_rknn/bench_tile.json

注意：读图 cv2.imread 不计入耗时，只计推理。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ros2_ws" / "src" / "uav_detector"))
from uav_detector.core import OnnxBackend, RknnBackend, TiledBackend  # noqa: E402

GRIDS = ["1x1", "2x2", "3x3"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--backend", default="onnx", choices=["onnx", "rknn"])
    ap.add_argument("--test", required=True)
    ap.add_argument("--n", type=int, default=20, help="测多少张（建议 20，够稳定又不慢）")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--warmup", type=int, default=3)
    ap.add_argument("--out", default="bench_tile.json")
    a = ap.parse_args()

    imgs = sorted(p for p in Path(a.test).expanduser().iterdir()
                  if p.suffix.lower() in (".jpg", ".jpeg", ".png"))[:a.n]
    if not imgs:
        raise SystemExit(f"!! {a.test} 没图")
    frames = [cv2.imread(str(p)) for p in imgs]
    frames = [f for f in frames if f is not None]
    print(f"测速用 {len(frames)} 张，尺寸 {frames[0].shape[1]}x{frames[0].shape[0]}")

    base = (RknnBackend(a.model, imgsz=a.imgsz, conf=a.conf) if a.backend == "rknn"
            else OnnxBackend(a.model, imgsz=a.imgsz, conf=a.conf))

    result: dict[str, dict] = {}
    for grid in GRIDS:
        backend = base
        if grid != "1x1":
            nx, ny = (int(v) for v in grid.split("x"))
            backend = TiledBackend(base, nx=nx, ny=ny, conf=a.conf, iou=0.45)
        for f in frames[:a.warmup]:
            backend.infer(f)
        ms: list[float] = []
        ndet = 0
        for f in frames:
            t0 = time.perf_counter()
            boxes = backend.infer(f)
            ms.append((time.perf_counter() - t0) * 1000.0)
            ndet += len(boxes)
        ms_sorted = sorted(ms)
        result[grid] = {
            "ms_mean": round(statistics.mean(ms), 2),
            "ms_median": round(statistics.median(ms), 2),
            "ms_p90": round(ms_sorted[int(len(ms_sorted) * 0.9) - 1], 2),
            "fps_mean": round(1000.0 / statistics.mean(ms), 2),
            "boxes_per_img": round(ndet / len(frames), 1),
        }
        r = result[grid]
        print(f"  {grid}: 均值 {r['ms_mean']} ms  中位 {r['ms_median']} ms  "
              f"P90 {r['ms_p90']} ms  ≈ {r['fps_mean']} FPS  检出 {r['boxes_per_img']} 框/图")

    base_ms = result["1x1"]["ms_mean"]
    for grid in GRIDS:
        result[grid]["slowdown_vs_1x1"] = round(result[grid]["ms_mean"] / base_ms, 2)
    print("相对整图倍率：" + "  ".join(f"{g}={result[g]['slowdown_vs_1x1']}x" for g in GRIDS))

    Path(a.out).expanduser().write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    print(f"[json] {a.out}")


if __name__ == "__main__":
    main()
