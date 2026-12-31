#!/usr/bin/env python3
"""把 bench_verify.py 的结果画成一张图：召回 vs 单帧耗时，四种策略一目了然。

    python plot_verify.py --json verify640.json --out docs/assets/verify.png
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")           # 无显示环境（ssh 里跑）
import matplotlib.pyplot as plt  # noqa: E402

# 中文字体：不带这个，图里所有中文都变成方块（matplotlib 默认字体没有 CJK）
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "WenQuanYi Micro Hei",
                                   "Source Han Sans SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

LABEL = {"single": "whole 640", "tiled": "2x2 tiles"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--out", default="verify.png")
    args = ap.parse_args()

    rep = json.loads(Path(args.json).read_text(encoding="utf-8"))
    runs = rep["runs"]
    names, rec, ms, colors = [], [], [], []
    for k, v in runs.items():
        if k == "single":
            names.append(LABEL["single"]); colors.append("#888888")
        elif k == "tiled":
            names.append(LABEL["tiled"]); colors.append("#2a6fdb")
        else:
            names.append(f"verify cover={k.split('_')[1]}"); colors.append("#c9622a")
        rec.append(v["recall"] * 100)
        ms.append(v["ms_median"])

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2), dpi=130)
    ax[0].bar(range(len(names)), rec, color=colors)
    ax[0].set_xticks(range(len(names)), names, rotation=20, ha="right", fontsize=9)
    ax[0].set_ylabel("Recall  (hits / 170 ref boxes)")
    ax[0].set_title("Recall: tiles help, verify does not catch up")
    for i, v in enumerate(rec):
        ax[0].text(i, v + 1, f"{v:.1f}%", ha="center", fontsize=9)
    ax[0].set_ylim(0, 105)
    ax[0].grid(axis="y", alpha=.25)

    ax[1].bar(range(len(names)), ms, color=colors)
    ax[1].set_xticks(range(len(names)), names, rotation=20, ha="right", fontsize=9)
    ax[1].set_ylabel("Latency per frame  (ms, CPU onnxruntime)")
    ax[1].set_title("Latency: high retile ratio makes it slower than full tiling")
    for i, v in enumerate(ms):
        ax[1].text(i, v + 3, f"{v:.0f}", ha="center", fontsize=9)
    ax[1].grid(axis="y", alpha=.25)

    fig.suptitle(f"whole-image vs full tiling vs verify-on-demand  (10 mosaics 1280x990, 170 targets)",
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(args.out, bbox_inches="tight")
    print(f"写入 {args.out}")


if __name__ == "__main__":
    main()

