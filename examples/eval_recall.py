#!/usr/bin/env python3
"""在任意图片目录 + 任意参考 JSON 上算召回。

用途：验证「换一批没见过的图，阈值会不会崩」，以及任何一次模型的精度回归。
不依赖 ROS，用系统 python 就能跑（只要装了 onnxruntime / rknnlite + opencv）。

参考 JSON 格式（`make_ref.py` 生成的 refs.json 就是这个形状）：
    {"bus.jpg": {"boxes": [{"xyxy": [x1,y1,x2,y2], "conf": 0.94, "cls": 5}, ...], "names": {...}}, ...}

用法：
    python3 examples/eval_recall.py --model yolo11n_640_split.onnx \\
        --test ~/datasets/holdout --ref holdout_refs.json --out holdout_bench.json
    # 同一套代码在旧测试集上跑一遍做对照（应该复现 95.9%）
    python3 examples/eval_recall.py --model yolo11n_640_split.onnx \\
        --test ~/datasets/test40 --ref refs.json --out test40_recheck.json
退出码：0 正常；2 目录与参考对不上（一张图都没重叠）时给出提示。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ros2_ws" / "src" / "uav_detector"))
from uav_detector.core import OnnxBackend, RknnBackend, TiledBackend  # noqa: E402


def iou(a: list[float], b: list[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def load_ref(raw) -> list[dict]:
    """兼容两种参考 JSON 形状：
    A) {img: {"boxes": [{"xyxy": [...], "cls": n}], "names": {...}}}   （早期 ref.json）
    B) {img: [{"cls": n, "score": s, "box": [x1,y1,x2,y2]}]}          （make_ref.py 的 refs.json）
    """
    if isinstance(raw, dict):
        raw = raw.get("boxes", [])
    out = []
    for r in raw:
        if isinstance(r, dict):
            xy = r.get("xyxy") or r.get("box")
            out.append({"xyxy": xy, "cls": r.get("cls", -1)})
        else:
            out.append({"xyxy": r, "cls": -1})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--backend", default="onnx", choices=["onnx", "rknn"])
    ap.add_argument("--test", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--iou", type=float, default=0.5, help="命中判据（默认 0.5，和历史一致）")
    ap.add_argument("--out", default="eval.json")
    ap.add_argument("--tile", default="", help="切片网格，如 2x2 / 3x3；空=整图输入")
    ap.add_argument("--tag", default="")
    args = ap.parse_args()

    refs = json.loads(Path(args.ref).read_text(encoding="utf-8"))
    test_dir = Path(args.test).expanduser()
    imgs = sorted([p for p in test_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp")])
    if not imgs:
        sys.exit(f"!! {test_dir} 里没有图片")
    only = [p for p in imgs if p.name in refs]
    if not only:
        sys.exit(f"!! {test_dir} 里没有一张图在参考 JSON 里（文件名对不上？）")

    backend = (
        RknnBackend(args.model, imgsz=args.imgsz, conf=args.conf)
        if args.backend == "rknn"
        else OnnxBackend(args.model, imgsz=args.imgsz, conf=args.conf)
    )
    if args.tile:
        # 切片：把大图切 nx×ny 个带重叠的窗口分别放大到 imgsz 再合并（SAHI 那套）。
        # NMS 阈值固定 0.45，和命中判据 --iou 解耦，否则调命中阈值会顺带改 NMS。
        nx, ny = (int(v) for v in args.tile.lower().split("x"))
        backend = TiledBackend(backend, nx=nx, ny=ny, conf=args.conf, iou=0.45)
        print(f"[tile] {nx}x{ny} 切片，重叠 0.2")

    n_ref = n_hit = n_det = 0
    per_img = []
    scores: list[float] = []
    t0 = time.perf_counter()
    for p in only:
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        got = backend.infer(bgr)
        t = time.perf_counter() - t0

        ref = load_ref(refs[p.name])
        used: set[int] = set()
        hit = 0
        for rb in ref:
            best, bi = 0.0, -1
            for i, g in enumerate(got):
                if i in used or (rb["cls"] >= 0 and g.cls != rb["cls"]):
                    continue
                v = iou([g.x1, g.y1, g.x2, g.y2], rb["xyxy"])
                if v > best:
                    best, bi = v, i
            if best >= args.iou and bi >= 0:
                used.add(bi)
                hit += 1
        n_ref += len(ref)
        n_hit += hit
        n_det += len(got)
        scores += [g.score for g in got]
        per_img.append(
            {"img": p.name, "ref": len(ref), "det": len(got), "hit": hit,
             "shape": [bgr.shape[1], bgr.shape[0]]}
        )
        t0 = time.perf_counter()

    recall = n_hit / n_ref if n_ref else 0.0
    out = {
        "tag": args.tag,
        "model": str(Path(args.model)),
        "backend": args.backend,
        "test_dir": str(test_dir),
        "n_img": len(per_img),
        "n_ref": n_ref,
        "n_det": n_det,
        "n_hit": n_hit,
        "recall": round(recall, 4),
        "hit_rate": round(n_hit / n_det, 4) if n_det else 0.0,
        "conf": args.conf,
        "iou_hit": args.iou,
        "score_median": round(statistics.median(scores), 4) if scores else None,
        "per_img": per_img,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"[{args.tag or test_dir.name}] {len(per_img)} 张 / {n_ref} 框  →  召回 {recall*100:.1f}%"
          f"  命中率 {out['hit_rate']*100:.1f}%  检出 {n_det}")
    worst = sorted(per_img, key=lambda x: (x["hit"] / x["ref"]) if x["ref"] else 1)[:3]
    for w in worst:
        r = w["hit"] / w["ref"] if w["ref"] else 1
        print(f"    漏得最多：{w['img']}  {w['hit']}/{w['ref']} = {r*100:.0f}%  检出 {w['det']}")
    print(f"[json] {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
