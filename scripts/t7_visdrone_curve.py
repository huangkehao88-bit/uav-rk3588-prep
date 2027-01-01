#!/usr/bin/env python3
"""把 VisDrone 三档切片的结果 + 测速结果画成一张诊断图。

     python3 scripts/t7_visdrone_curve.py --dir ~/Projects/smoke_rknn --out ~/Projects/smoke_rknn/visdrone_tile_curve.png

两联图：
  左：召回 / 命中率 随切片密度的变化（双轴）——召回上去了，但命中率同步掉，说明多出来的检出里有一半是重复或误检
  右：耗时随切片密度的变化（对数纵轴）——3x3 的召回只比 2x2 多 7 个点，却贵一倍

图注用英文，避免这台 VM 上中文字体缺失变方块。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

GRIDS = ["1x1", "2x2", "3x3"]
FILES = {
    "1x1": "visdrone_val_onnx.json",
    "2x2": "visdrone_val_onnx_tile2.json",
    "3x3": "visdrone_val_onnx_tile3.json",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="~/Projects/smoke_rknn")
    ap.add_argument("--out", default="~/Projects/smoke_rknn/visdrone_tile_curve.png")
    a = ap.parse_args()
    d = Path(a.dir).expanduser()

    recall, hit, ndet, ms = [], [], [], []
    for g in GRIDS:
        j = json.loads((d / FILES[g]).read_text())
        recall.append(j["recall"] * 100)
        hit.append(j["hit_rate"] * 100)
        ndet.append(j["n_det"] / j["n_img"])
        try:
            b = json.loads((d / "bench_tile.json").read_text())
            ms.append(b[g]["ms_mean"])
        except Exception:
            ms.append(float("nan"))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.4), dpi=150)

    x = range(len(GRIDS))
    ax1.plot(x, recall, "o-", color="#c62828", lw=2.2, ms=8, label="recall (GT matched)")
    ax1.plot(x, hit, "s--", color="#1565c0", lw=1.6, ms=6, label="precision-like hit rate")
    for i, v in enumerate(recall):
        ax1.annotate(f"{v:.1f}%", (i, v), textcoords="offset points", xytext=(0, 9),
                     ha="center", fontsize=9, color="#c62828", fontweight="bold")
    for i, v in enumerate(hit):
        ax1.annotate(f"{v:.1f}%", (i, v), textcoords="offset points", xytext=(0, -16),
                     ha="center", fontsize=8, color="#1565c0")
    ax1.set_xticks(list(x))
    ax1.set_xticklabels([f"tile {g}" for g in GRIDS])
    ax1.set_ylabel("percent (%)")
    ax1.set_ylim(0, 100)
    ax1.set_title("VisDrone-DET val, 548 imgs / 37,182 GT boxes\n"
                  "yolo11n 640 FP32 ONNX, conf 0.25, IoU 0.5", fontsize=9.5)
    ax1.grid(alpha=0.3, ls=":")
    ax1.legend(fontsize=8, loc="center right")

    ax2.bar([f"tile {g}" for g in GRIDS], ms, color=["#90a4ae", "#4db6ac", "#ef6c00"], width=0.55)
    for i, v in enumerate(ms):
        if v == v:
            ax2.annotate(f"{v:.0f} ms\n{v and 1000 / v:.1f} FPS", (i, v),
                         textcoords="offset points", xytext=(0, 4), ha="center", fontsize=8.5)
    ax2.set_ylabel("ms per frame (CPU, 8 vCPU)")
    ax2.set_ylim(0, max([m for m in ms if m == m] or [1]) * 1.28)
    ax2.set_title("cost of tiling — recall gain flattens, cost doesn't", fontsize=9.5)
    ax2.grid(axis="y", alpha=0.3, ls=":")

    fig.tight_layout()
    out = Path(a.out).expanduser()
    fig.savefig(out)
    print(f"[png] {out}")
    print("检出框/图：" + "  ".join(f"{g}={n:.1f}" for g, n in zip(GRIDS, ndet)))


if __name__ == "__main__":
    main()
