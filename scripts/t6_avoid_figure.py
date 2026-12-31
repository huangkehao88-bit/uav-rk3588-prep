#!/usr/bin/env python3
"""把「开避让 / 关避让」两轮巡检轨迹图拼成一张对比图，方便贴进文档。

    python3 scripts/t6_avoid_figure.py            # 默认读 /tmp/avoid_{on,off}
    python3 scripts/t6_avoid_figure.py --out docs/assets/step6_avoid_sitl.png

两张图都是 patrol_logger 画的同一张地面纹理，世界原点同为纹理中心，
所以按像素中心对称裁同一块区域，裁出来的就是同一个世界范围。
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np


def crop_center(img: np.ndarray, half: int) -> np.ndarray:
    h, w = img.shape[:2]
    cy, cx = h // 2, w // 2
    y0, y1 = max(0, cy - half), min(h, cy + half)
    x0, x1 = max(0, cx - half), min(w, cx + half)
    return img[y0:y1, x0:x1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--on_dir", default="/tmp/avoid_on")
    ap.add_argument("--off_dir", default="/tmp/avoid_off")
    ap.add_argument("--half", type=int, default=250, help="裁剪半径（纹理像素）")
    ap.add_argument("--out", default="docs/assets/step6_avoid_sitl.png")
    a = ap.parse_args()

    panels = []
    for tag, d, title in (("off", a.off_dir, "avoid = OFF  (flies straight through)"),
                          ("on", a.on_dir, "avoid = ON   (potential field + tangential)")):
        p = os.path.join(d, "patrol_track.png")
        img = cv2.imread(p)
        if img is None:
            raise SystemExit(f"读不到 {p}")
        img = crop_center(img, a.half)
        s = None
        try:
            with open(os.path.join(d, "patrol_summary.json"), encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            pass
        if s is not None:
            line1 = f"{title}"
            line2 = (f"min_clear {s.get('min_clear_m'):+.2f} m   path {s.get('path_len_m')} m   "
                     f"crossed={s.get('crossed_obstacle')}")
        else:
            line1, line2 = title, ""
        h, w = img.shape[:2]
        bar = np.full((64, w, 3), 255, dtype=np.uint8)
        cv2.putText(bar, line1, (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (30, 30, 30), 2)
        cv2.putText(bar, line2, (10, 52), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (0, 0, 200) if "OFF" in title else (0, 130, 0), 2)
        panels.append(np.vstack([bar, img]))

    hh = min(p.shape[0] for p in panels)
    panels = [p[:hh] for p in panels]
    out = np.hstack(panels)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    cv2.imwrite(a.out, out)
    print(f"写出 {a.out}  {out.shape[1]}x{out.shape[0]}")


if __name__ == "__main__":
    main()
