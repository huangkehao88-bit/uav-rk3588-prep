#!/usr/bin/env python3
"""把 VisDrone2019-DET 的标注转成 eval_recall.py 能吃的 refs.json，同时统计「这批图到底难在哪」。

    python3 examples/visdrone_to_refs.py \\
        --root ~/datasets/visdrone/VisDrone2019-DET-val \\
        --out ~/datasets/visdrone/visdrone_val_refs.json \\
        --stats ~/Projects/smoke_rknn/visdrone_val_stats.json

VisDrone 标注每行 8 个字段：
    bbox_left,bbox_top,bbox_width,bbox_height,score,category,truncation,occlusion
score=0 表示这一框"被忽略"，category 0 是忽略区域，11 是 others，这两种都不参与评测。

只保留 COCO 有对应概念的类：
    1 pedestrian -> 0 person     2 people    -> 0 person
    3 bicycle    -> 1 bicycle    4 car       -> 2 car
    5 van        -> 2 car        6 truck     -> 7 truck
    9 bus        -> 5 bus       10 motor     -> 3 motorcycle
丢掉 tricycle(7) / awning-tricycle(8) / others(11)：COCO 里没有对应类别，硬映射成
motorcycle 会让「召回」这个指标失去意义（模型压根没见过这类目标的训练样本）。
丢掉多少会写进 stats，不藏。

难度统计按「缩到 640 输入后框的等效边长」算 —— 那才是模型真正看到的分辨率。
VisDrone 原图多为 2000×1500，整图喂 640 相当于把目标再缩小 3 倍。
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path

import cv2

# VisDrone category -> COCO class id（None = 丢弃）
MAP = {1: 0, 2: 0, 3: 1, 4: 2, 5: 2, 6: 7, 9: 5, 10: 3}
DROP_NAME = {7: "tricycle", 8: "awning-tricycle", 11: "others", 0: "ignored-region"}
COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant "
        "stop_sign parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe "
        "backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite bat_glove "
        "skateboard surfboard racket bottle wine_glass cup fork knife spoon bowl banana apple "
        "sandwich orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed "
        "dining_table toilet tv laptop mouse remote keyboard cell_phone microwave oven toaster "
        "sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="~/datasets/visdrone/VisDrone2019-DET-val")
    ap.add_argument("--out", default="~/datasets/visdrone/visdrone_val_refs.json")
    ap.add_argument("--stats", default="~/Projects/smoke_rknn/visdrone_val_stats.json")
    ap.add_argument("--imgsz", type=int, default=640)
    a = ap.parse_args()

    root = Path(a.root).expanduser()
    img_dir, ann_dir = root / "images", root / "annotations"
    imgs = sorted(p for p in img_dir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if not imgs:
        raise SystemExit(f"!! {img_dir} 里没有图片")

    refs: dict[str, list[dict]] = {}
    dropped = {v: 0 for v in DROP_NAME.values()}
    per_cls: dict[str, int] = {}
    sizes: list[float] = []
    boxes_per_img: list[int] = []
    n_total = n_kept = 0

    for p in imgs:
        ann = ann_dir / (p.stem + ".txt")
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        ih, iw = bgr.shape[:2]
        items: list[dict] = []
        if ann.exists():
            for line in ann.read_text().splitlines():
                line = line.strip()
                if not line:
                    continue
                f = line.split(",")
                if len(f) < 6:
                    continue
                n_total += 1
                x, y, w, h = (float(v) for v in f[:4])
                score, cat = float(f[4]), int(float(f[5]))
                if score == 0.0 or cat not in MAP:
                    name = DROP_NAME.get(cat, f"cat{cat}")
                    dropped[name] = dropped.get(name, 0) + 1
                    continue
                if w <= 1 or h <= 1:
                    dropped["too-small"] = dropped.get("too-small", 0) + 1
                    continue
                cls = MAP[cat]
                items.append({"cls": cls, "score": 1.0, "box": [x, y, x + w, y + h]})
                per_cls[COCO[cls]] = per_cls.get(COCO[cls], 0) + 1
                # 缩到 imgsz 后的等效边长（几何平均）
                sizes.append(math.sqrt(max(w * a.imgsz / iw, 1e-6) * max(h * a.imgsz / ih, 1e-6)))
                n_kept += 1
        refs[p.name] = items
        boxes_per_img.append(len(items))

    sizes_sorted = sorted(sizes)
    def pct(thr: float) -> int:
        return sum(1 for s in sizes_sorted if s < thr)

    stats = {
        "dataset": "VisDrone2019-DET-val",
        "n_img": len(refs),
        "imgsz": a.imgsz,
        "boxes_total_in_annotations": n_total,
        "boxes_kept": n_kept,
        "boxes_dropped": dropped,
        "per_coco_class": dict(sorted(per_cls.items(), key=lambda kv: -kv[1])),
        "boxes_per_img": {"mean": round(statistics.mean(boxes_per_img), 1),
                          "median": statistics.median(boxes_per_img),
                          "max": max(boxes_per_img)},
        "size_px_at_imgsz": {
            "lt_8": pct(8), "lt_16": pct(16), "lt_32": pct(32), "ge_32": n_kept - pct(32),
            "median": round(statistics.median(sizes_sorted), 2) if sizes_sorted else None,
        },
        "note": "size 为 sqrt(w640*h640) 的等效边长；COCO 的 small 定义是边长 <32 px",
    }
    Path(a.out).expanduser().write_text(json.dumps(refs, ensure_ascii=False), encoding="utf-8")
    Path(a.stats).expanduser().write_text(json.dumps(stats, ensure_ascii=False, indent=2),
                                          encoding="utf-8")

    s = stats["size_px_at_imgsz"]
    print(f"图片 {stats['n_img']} 张，标注框 {n_total}，保留 {n_kept}，丢弃 {n_total - n_kept}")
    print(f"每图框数：均值 {stats['boxes_per_img']['mean']}，中位 {stats['boxes_per_img']['median']}，"
          f"最多 {stats['boxes_per_img']['max']}")
    print(f"缩到 {a.imgsz} 后框的等效边长：中位 {s['median']} px；"
          f"<8px {s['lt_8'] / n_kept * 100:.1f}% / <16px {s['lt_16'] / n_kept * 100:.1f}% / "
          f"<32px {s['lt_32'] / n_kept * 100:.1f}%")
    print("类别分布：" + "  ".join(f"{k}={v}" for k, v in stats["per_coco_class"].items()))
    print("丢弃原因：" + "  ".join(f"{k}={v}" for k, v in dropped.items() if v))
    print(f"[refs] {a.out}\n[stats] {a.stats}")


if __name__ == "__main__":
    main()
