#!/usr/bin/env python3
"""对拍 + 计时：拿节点里的 OnnxBackend 去比 ultralytics 导出的基准框。

为什么必须做：节点里自己实现了 letterbox 和 NMS，坐标反算一旦写错，
框会整体偏移、或按错类别压制——**Rviz 里看着「有框」根本发现不了**。
所以用官方 predict 当基准，逐框算 IoU。

用法（rknn 环境 + ROS 路径）：
    python3 check_detector.py --onnx yolo11n.onnx --img bus.jpg --ref ref.json --out bus_det.jpg
"""
from __future__ import annotations

import argparse
import json
import time

import cv2
import numpy as np


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / max(area, 1e-9)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--img", required=True)
    ap.add_argument("--ref", help="dump_reference.py 产出的 ref.json")
    ap.add_argument("--out", default="check_det.jpg")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--repeat", type=int, default=20)
    args = ap.parse_args()

    from detector_core import OnnxBackend      # 与节点完全同一套实现

    img = cv2.imread(args.img)
    assert img is not None, f"读不到图片 {args.img}"
    print(f"输入 {args.img}  {img.shape[1]}x{img.shape[0]}")

    be = OnnxBackend(args.onnx, args.imgsz)
    mine = be.infer(img)
    print(f"节点实现：{len(mine)} 个框")

    names: dict[int, str] = {}
    if args.ref:
        with open(args.ref) as f:
            ref_all = json.load(f)
        key = args.img.split("/")[-1]
        entry = ref_all[key]
        names = {int(k): v for k, v in entry["names"].items()}
        ref = [(b["xyxy"], b["conf"], b["cls"]) for b in entry["boxes"]]
        print(f"官方基准：{len(ref)} 个框")

        used, matched = set(), []
        for b in mine:
            best, best_i = 0.0, -1
            for i, (xyxy, _, c) in enumerate(ref):
                if i in used or c != b.cls:
                    continue
                v = iou([b.x1, b.y1, b.x2, b.y2], xyxy)
                if v > best:
                    best, best_i = v, i
            if best_i >= 0 and best > 0.5:
                used.add(best_i)
                matched.append(best)

        print(f"\n匹配成功 {len(matched)}/{len(mine)}，基准未被匹配 {len(ref) - len(used)}")
        if matched:
            print(f"IoU 均值 {np.mean(matched):.4f}  最小 {np.min(matched):.4f}")
        ok = len(matched) == len(ref) == len(mine)
        print("判定：" + ("PASS（框数/类别/位置全一致）" if ok else "有差异，看图确认"))

    for _ in range(3):
        be.infer(img)
    t0 = time.perf_counter()
    for _ in range(args.repeat):
        be.infer(img)
    ms = (time.perf_counter() - t0) / args.repeat * 1000
    print(f"\n节点实现单帧 {ms:.1f} ms（含 letterbox + 推理 + NMS，CPU onnxruntime）")

    vis = img.copy()
    for b in mine:
        label = f"{names.get(b.cls, b.cls)}:{b.score:.2f}"
        cv2.rectangle(vis, (int(b.x1), int(b.y1)), (int(b.x2), int(b.y2)), (0, 255, 0), 2)
        cv2.putText(vis, label, (int(b.x1), max(int(b.y1) - 5, 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
    cv2.imwrite(args.out, vis)
    print(f"标注图已写 {args.out}")


if __name__ == "__main__":
    main()
