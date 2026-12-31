#!/usr/bin/env python3
"""把 ultralytics 官方 predict 的结果导成 JSON，作为对拍基准（在 yolo 环境里跑）。"""
from __future__ import annotations

import argparse
import json

import cv2


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pt", required=True)
    ap.add_argument("--imgs", nargs="+", required=True)
    ap.add_argument("--out", default="ref.json")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--iou", type=float, default=0.45)
    args = ap.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.pt)
    out = {}
    for path in args.imgs:
        img = cv2.imread(path)
        r = model.predict(img, imgsz=args.imgsz, conf=args.conf, iou=args.iou, verbose=False)[0]
        out[path.split("/")[-1]] = {
            "boxes": [
                {"xyxy": [round(v, 2) for v in xyxy], "conf": round(float(c), 5), "cls": int(k)}
                for xyxy, c, k in zip(r.boxes.xyxy.tolist(), r.boxes.conf.tolist(), r.boxes.cls.tolist())
            ],
            "names": {int(k): v for k, v in r.names.items()},
        }
        print(f"{path}: {len(out[path.split('/')[-1]]['boxes'])} 个框")

    with open(args.out, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print(f"基准已写 {args.out}")


if __name__ == "__main__":
    main()
