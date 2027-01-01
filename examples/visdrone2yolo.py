#!/usr/bin/env python3
"""VisDrone2019-DET → YOLO 格式数据集（给 ultralytics 微调用）

    python examples/visdrone2yolo.py \
        --src D:/datasets/visdrone/VisDrone2019-DET-train \
        --out D:/datasets/visdrone_yolo

输出结构（ultralytics 标准）：
    <out>/images/train/*.jpg      默认用硬链接，不额外占盘；跨盘时自动退回复制
    <out>/labels/train/*.txt      每行 `cls cx cy w h`，全部归一化到 0~1
    <out>/data.yaml               nc=6 + 类名

只用 VisDrone 里 COCO 有对应概念的 6 类，顺序固定（训练出来的模型类别顺序就是这个）：

    0 person       <- pedestrian(1), people(2)
    1 bicycle      <- bicycle(3)
    2 car          <- car(4), van(5)
    3 motorcycle   <- motor(10)
    4 bus          <- bus(9)
    5 truck        <- truck(6)

丢弃 tricycle(7) / awning-tricycle(8) / others(11) / ignored 区域(0) / score==0 的框：
这四类在 COCO 里没有对应概念，硬塞进 car 会让模型学到矛盾的标签。丢弃数量会打印，不藏。

注意：VisDrone 的 bbox 是 `left,top,width,height`（绝对像素），不是 xyxy，也不是归一化。
"""
from __future__ import annotations

import argparse
import os
import shutil
from collections import Counter
from pathlib import Path

# VisDrone category -> 本数据集的类序号（None 表示丢弃）
MAP = {1: 0, 2: 0, 3: 1, 4: 2, 5: 2, 10: 3, 9: 4, 6: 5}
NAMES = ["person", "bicycle", "car", "motorcycle", "bus", "truck"]
DROP = {7: "tricycle", 8: "awning-tricycle", 11: "others", 0: "ignored-region"}


def img_size(path: Path) -> tuple[int, int]:
    """只读图片头部拿宽高，不解码整张图（6471 张能省几十秒）。"""
    from PIL import Image

    with Image.open(path) as im:
        return im.size  # (w, h)


def convert(src: Path, out: Path, split: str, link: bool) -> Counter:
    img_dir, ann_dir = src / "images", src / "annotations"
    if not img_dir.is_dir():
        raise SystemExit(f"!! 找不到 {img_dir}")

    o_img, o_lab = out / "images" / split, out / "labels" / split
    o_img.mkdir(parents=True, exist_ok=True)
    o_lab.mkdir(parents=True, exist_ok=True)

    stats: Counter = Counter()
    exts = (".jpg", ".jpeg", ".png")
    for p in sorted(x for x in img_dir.iterdir() if x.suffix.lower() in exts):
        w, h = img_size(p)
        if w <= 0 or h <= 0:
            stats["坏图"] += 1
            continue

        lines: list[str] = []
        ann = ann_dir / (p.stem + ".txt")
        if ann.exists():
            for raw in ann.read_text().splitlines():
                f = raw.strip().split(",")
                if len(f) < 6:
                    continue
                bx, by, bw, bh = (float(v) for v in f[:4])
                score, cat = float(f[4]), int(float(f[5]))
                if score == 0.0 or cat not in MAP:
                    stats[f"丢弃-{DROP.get(cat, f'cat{cat}')}"] += 1
                    continue
                if bw <= 1 or bh <= 1:
                    stats["丢弃-太小"] += 1
                    continue
                cx, cy = (bx + bw / 2) / w, (by + bh / 2) / h
                nw, nh = bw / w, bh / h
                # 裁剪到 [0,1]：VisDrone 里有少量框越界，不裁会让 ultralytics 报警告
                cx, cy = min(max(cx, 0.0), 1.0), min(max(cy, 0.0), 1.0)
                nw, nh = min(max(nw, 1e-6), 1.0), min(max(nh, 1e-6), 1.0)
                lines.append(f"{MAP[cat]} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}")
                stats[f"类-{NAMES[MAP[cat]]}"] += 1

        # 一张图没有任何有效框时也要建空 label 文件：ultralytics 见到空 txt 才当成纯背景图，
        # 缺文件会被记成 missing label 并从统计里剔除
        (o_lab / (p.stem + ".txt")).write_text("\n".join(lines), encoding="utf-8")

        dst = o_img / p.name
        if dst.exists():
            continue
        try:
            if link:
                os.link(p, dst)
                stats["硬链接"] += 1
            else:
                raise OSError
        except OSError:
            shutil.copy2(p, dst)
            stats["复制"] += 1
        stats["图片"] += 1

    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="VisDrone2019-DET-train 或 -val 目录")
    ap.add_argument("--out", required=True, help="输出根目录")
    ap.add_argument("--split", default="train", choices=["train", "val"])
    ap.add_argument("--copy", action="store_true", help="强制复制而不是硬链接")
    a = ap.parse_args()

    out = Path(a.out).expanduser()
    stats = convert(Path(a.src).expanduser(), out, a.split, link=not a.copy)

    yaml_path = out / "data.yaml"
    path_line = str(out).replace("\\", "/")
    yaml_path.write_text(
        "# VisDrone2019-DET -> YOLO，由 examples/visdrone2yolo.py 生成\n"
        f"path: {path_line}\n"
        f"train: images/train\n"
        f"val: images/val\n"
        f"nc: {len(NAMES)}\n"
        f"names: {NAMES}\n",
        encoding="utf-8",
    )

    print(f"[{a.split}] 图片 {stats['图片']} 张（硬链接 {stats['硬链接']} / 复制 {stats['复制']}）")
    for k in sorted(stats):
        if k.startswith("类-"):
            print(f"  {k}: {stats[k]}")
    drops = {k: v for k, v in stats.items() if k.startswith("丢弃")}
    if drops:
        print("  丢弃：" + "  ".join(f"{k[3:]}={v}" for k, v in drops.items()))
    print(f"[yaml] {yaml_path}")


if __name__ == "__main__":
    main()
