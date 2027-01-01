"""用新权重在几张 val 图上出预测可视化，拼成一张对比图。

目的是肉眼看一眼真实检出效果，不是看数字。数字在 results.md，这里看的是
"框得准不准、漏没漏、小目标能不能抓住"。
"""

import sys
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

REPO = Path(__file__).resolve().parent.parent
W = REPO / "runs" / "full_b12_100e" / "weights" / "best.pt"
VAL = Path(r"D:\datasets\visdrone_yolo\images\val")
OUT = REPO / "docs" / "assets" / "val_predictions.jpg"

# 挑四张：一张密集路口、一张稀疏的，尽量覆盖不同场景
NAMES = [
    "0000001_02999_d_0000005.jpg",
    "0000006_00159_d_0000014.jpg",
    "0000016_00899_d_0000006.jpg",
    "0000071_03200_d_0000010.jpg",
]

print(f"权重 {W}  ({W.stat().st_size/1e6:.2f} MB)")
model = YOLO(str(W))

# 不猜文件名，直接从前 60 张里按检出框数挑：两张最密的、两张最疏的，
# 这样一张图能同时看到"密集场景会不会糊成一团"和"稀疏场景会不会漏"
cands = sorted(VAL.glob("*.jpg"))[:60]
scored = []
for p in cands:
    r = model.predict(str(p), imgsz=640, conf=0.25, verbose=False)[0]
    scored.append((len(r.boxes), p))
scored.sort(reverse=True)
picked = [p for _, p in scored[:2]] + [p for _, p in scored[-2:]]
print(f"候选 {len(cands)} 张，检出框数范围 {scored[-1][0]} ~ {scored[0][0]}")
print(f"选中 {[p.name for p in picked]}")

tiles = []
for p in picked:
    r = model.predict(str(p), imgsz=640, conf=0.25, verbose=False)[0]
    vis = r.plot()                      # ultralytics 自带的画框，自带颜色和图例
    nbox = len(r.boxes)
    # 标上文件名和框数，方便对照
    cv2.rectangle(vis, (0, 0), (vis.shape[1], 46), (0, 0, 0), -1)
    cv2.putText(vis, f"{p.name[:22]}   {nbox} boxes", (10, 32),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)
    tiles.append(vis)
    print(f"  {p.name}  {nbox} 框")

if not tiles:
    sys.exit("一张都没出，检查文件名")

# 2x2 拼图，每格统一缩到 960 宽
W_TILE = 960
scaled = []
for t in tiles[:4]:
    h = int(t.shape[0] * W_TILE / t.shape[1])
    scaled.append(cv2.resize(t, (W_TILE, h), interpolation=cv2.INTER_AREA))

while len(scaled) < 4:
    scaled.append(np.zeros_like(scaled[0]))

top = np.hstack([scaled[0], scaled[1]])
bot = np.hstack([scaled[2], scaled[3]])
grid = np.vstack([top, bot])

OUT.parent.mkdir(parents=True, exist_ok=True)
cv2.imwrite(str(OUT), grid, [cv2.IMWRITE_JPEG_QUALITY, 88])
print(f"\n已存 {OUT}  ({grid.shape[1]}x{grid.shape[0]})")
