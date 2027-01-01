"""把训练集样本连同标注框画出来，看清「模型训练时到底看到什么」。

用法：
    python examples/show_train_samples.py                    # 随机 4 张
    python examples/show_train_samples.py --n 6 --seed 7     # 随机 6 张、换随机种子
    python examples/show_train_samples.py --pick 0000006_00159_d_0000000

输出：
    docs/assets/train_samples.jpg   2 列拼图，每格左上角标图片名和框数
"""
import argparse
import random
from pathlib import Path

import cv2
import numpy as np

ROOT = Path("D:/datasets/visdrone_yolo")
NAMES = ["person", "bicycle", "car", "motorcycle", "bus", "truck"]
COLORS = [
    (60, 60, 255),    # person     红
    (255, 220, 60),   # bicycle    青黄
    (60, 220, 60),    # car        绿
    (60, 200, 255),   # motorcycle 橙黄
    (255, 120, 60),   # bus        蓝
    (220, 80, 220),   # truck      紫
]
CELL_W = 900
CELL_H = 675   # 统一 letterbox 到 4:3，避免各图宽高比不同拼出大片黑边


def load_label(path):
    boxes = []
    if not path.exists():
        return boxes
    for line in path.read_text().splitlines():
        p = line.split()
        if len(p) < 5:
            continue
        c = int(float(p[0]))
        cx, cy, w, h = (float(x) for x in p[1:5])
        boxes.append((c, cx, cy, w, h))
    return boxes


def letterbox(img, dst_w, dst_h):
    """等比缩放后居中放置，返回 (画布, 缩放比, x偏移, y偏移)。"""
    h, w = img.shape[:2]
    s = min(dst_w / w, dst_h / h)
    nw, nh = int(w * s), int(h * s)
    canvas = np.full((dst_h, dst_w, 3), 24, dtype=np.uint8)
    ox, oy = (dst_w - nw) // 2, (dst_h - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
    return canvas, s, ox, oy


def draw(img_path, lbl_path, zoom=None):
    img = cv2.imread(str(img_path))
    if img is None:
        return None, 0
    h, w = img.shape[:2]
    boxes = load_label(lbl_path)

    # zoom=(cx, cy, size)：先裁一块原图，再 letterbox
    crop = (0, 0, w, h)
    if zoom:
        zx, zy, zs = zoom
        x1, y1 = max(0, int(zx - zs / 2)), max(0, int(zy - zs / 2))
        crop = (x1, y1, min(w, x1 + zs), min(h, y1 + zs))

    canvas, s, ox, oy = letterbox(img, CELL_W, CELL_H)
    # 如果指定了 zoom，单独处理：在裁剪块上重新映射框
    if zoom:
        x0, y0, x2, y2 = crop
        sub = img[y0:y2, x0:x2]
        canvas, s, ox, oy = letterbox(sub, CELL_W, CELL_H)

    h2, w2 = canvas.shape[:2]
    counts = {}
    for c, cx, cy, bw, bh in boxes:
        # 归一化坐标 → 原图像素 → 裁剪坐标系 → 画布坐标
        px, py = cx * w, cy * h
        pw, ph = bw * w, bh * h
        if zoom:
            x0, y0, x2, y2 = crop
            px, py, pw, ph = px - x0, py - y0, pw, ph
        X1 = int(px - pw / 2);  Y1 = int(py - ph / 2)
        X2 = int(px + pw / 2);  Y2 = int(py + ph / 2)
        if X2 <= 0 or Y2 <= 0 or X1 >= (x2 - x0 if zoom else w) or Y1 >= (y2 - y0 if zoom else h):
            continue  # 完全在裁剪框外
        color = COLORS[c] if c < len(COLORS) else (200, 200, 200)
        cv2.rectangle(canvas, (ox + int(X1 * s), oy + int(Y1 * s)),
                      (ox + int(X2 * s), oy + int(Y2 * s)), color, 2)
        counts[c] = counts.get(c, 0) + 1

    header = f"{img_path.stem}   total={len(boxes)}"
    stat = "  ".join(f"{NAMES[c]}={n}" for c, n in sorted(counts.items()))
    cv2.rectangle(canvas, (0, 0), (w2, 52), (0, 0, 0), -1)
    cv2.putText(canvas, header, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(canvas, stat, (8, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (150, 220, 255), 1, cv2.LINE_AA)
    return canvas, len(boxes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=4, help="抽几张")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--pick", nargs="*", help="直接指定图片名（不含扩展名）")
    ap.add_argument("--out", default="docs/assets/train_samples.jpg")
    args = ap.parse_args()

    imgs = sorted((ROOT / "images" / "train").glob("*.jpg"))
    if not imgs:
        raise SystemExit(f"没找到图片，检查 {ROOT}/images/train")

    if args.pick:
        stems = set(args.pick)
        chosen = [p for p in imgs if p.stem in stems]
    else:
        random.seed(args.seed)
        chosen = random.sample(imgs, min(args.n, len(imgs)))

    cells = []
    for p in chosen:
        cell, n = draw(p, ROOT / "labels" / "train" / (p.stem + ".txt"))
        if cell is not None:
            cells.append(cell)
            print(f"{p.stem}  {n} 框")

    if not cells:
        raise SystemExit("没有可用样本")

    # 所有格子已经是统一尺寸，直接 2 列拼
    while len(cells) % 2:
        cells.append(np.full((CELL_H, CELL_W, 3), 32, dtype=np.uint8))
    rows = [np.hstack(cells[i:i + 2]) for i in range(0, len(cells), 2)]
    grid = np.vstack(rows)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), grid, [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(f"\n输出 {out}  {grid.shape[1]}x{grid.shape[0]}")


if __name__ == "__main__":
    main()
