#!/usr/bin/env python3
"""把 bench.json 画成一张三栏图，直接贴进 docs/results.md。

    python plot_results.py --json bench.json --out ~/assets/bench.png

栏杆图（matplotlib）。中文字体找不到时自动退回英文标签，不让图变成一堆方框。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

CJK_CANDIDATES = ["WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Noto Sans CJK SC",
                  "Source Han Sans SC", "Microsoft YaHei", "SimHei"]


def pick_font() -> str | None:
    have = {f.name for f in font_manager.fontManager.ttflist}
    for n in CJK_CANDIDATES:
        if n in have:
            return n
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="bench.json")
    ap.add_argument("--out", default="bench.png")
    ap.add_argument("--dpi", type=int, default=160)
    args = ap.parse_args()

    rep = json.loads(Path(args.json).read_text(encoding="utf-8"))
    font = pick_font()
    if font:
        plt.rcParams["font.sans-serif"] = [font]
    plt.rcParams["axes.unicode_minus"] = False

    T = (lambda zh, en: zh) if font else (lambda zh, en: en)

    res = rep["resolution"]
    sizes = [r["imgsz"] for r in res]
    fy = [r["fp32"]["recall"] * 100 for r in res]
    iy = [r["int8"]["recall"] * 100 for r in res]
    fm = [r["fp32"]["ms_median"] for r in res]
    mb = [r["size_mb"] for r in res]

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.4))

    # ① 召回 vs 输入分辨率
    a = ax[0]
    a.plot(sizes, fy, "o-", color="#1f77b4", label="fp32 (ONNX CPU)")
    a.plot(sizes, iy, "s--", color="#d62728", label="INT8 (RKNN 模拟器)")
    for x, y1, y2 in zip(sizes, fy, iy):
        a.annotate(f"{y1:.0f}%", (x, y1), textcoords="offset points", xytext=(0, 8),
                   ha="center", fontsize=8, color="#1f77b4")
        a.annotate(f"{y2:.0f}%", (x, y2), textcoords="offset points", xytext=(0, -14),
                   ha="center", fontsize=8, color="#d62728")
    a.set_xlabel(T("输入分辨率 imgsz", "input imgsz"))
    a.set_ylabel(T("召回（相对官方 predict@640）%", "recall vs official predict@640 (%)"))
    a.set_title(T("① 降分辨率的代价", "① cost of lower resolution"))
    a.set_ylim(0, 105)
    a.set_xticks(sizes)
    a.set_xticklabels([str(s) for s in sizes])
    a.invert_xaxis()
    a.grid(alpha=0.3)
    a.legend(fontsize=8)

    # ② 耗时与体积（只放 CPU 上的 fp32；模拟器的毫秒数没有物理意义，不画进来免得被引用）
    a = ax[1]
    x = range(len(sizes))
    bars = a.bar(list(x), fm, 0.55, color="#1f77b4")
    for b, ms, m in zip(bars, fm, mb):
        a.annotate(f"{ms:.0f} ms", (b.get_x() + b.get_width() / 2, ms),
                   textcoords="offset points", xytext=(0, 4), ha="center", fontsize=8)
    a.set_xticks(list(x))
    a.set_xticklabels([f"{s}\n{m:.1f} MB" for s, m in zip(sizes, mb)], fontsize=9)
    a.set_xlabel(T("输入分辨率 / INT8 模型体积", "imgsz / INT8 model size"))
    a.set_ylabel(T("单帧 ms（虚拟机 CPU，含前后处理）", "ms per frame (VM CPU, incl. pre/post)"))
    a.set_title(T("② 耗时的代价", "② cost in latency"))
    a.grid(alpha=0.3, axis="y")

    # ③ 拼图（小目标）实验
    a = ax[2]
    m = rep.get("mosaic")
    if m:
        BLUE, RED = (0.12, 0.47, 0.71), (0.84, 0.15, 0.16)
        keys = [("single_fp32", "整图 fp32", "single fp32", BLUE + (0.5,)),
                ("single_int8", "整图 INT8", "single INT8", RED + (0.5,)),
                ("tiled_fp32", "切片 fp32", "tiled fp32", BLUE + (1.0,)),
                ("tiled_int8", "切片 INT8", "tiled INT8", RED + (1.0,))]
        names = [T(zh, en) for _, zh, en, _ in keys]
        vals = [m[k]["recall"] * 100 for k, *_ in keys]
        cols = [c for *_, c in keys]
        bars = a.bar(names, vals, color=cols, edgecolor="white")
        for b, v, k in zip(bars, vals, [k for k, *_ in keys]):
            a.annotate(f"{v:.0f}%\n{m[k]['ms_median']:.0f} ms", (b.get_x() + b.get_width() / 2, v),
                       textcoords="offset points", xytext=(0, 4), ha="center", fontsize=8)
        a.set_ylim(0, 118)
        a.set_ylabel(T("召回（相对各图原始尺度）%", "recall vs per-image reference (%)"))
        a.set_title(T(f"③ {m['imgsz']} 整图 vs 2×2 切片（{m['n_img']} 张拼图）",
                      f"③ single vs 2x2 tiled ({m['n_img']} mosaics)"))
        a.tick_params(axis="x", labelsize=9)
        a.grid(alpha=0.3, axis="y")

    fig.tight_layout()
    fig.savefig(args.out, dpi=args.dpi, bbox_inches="tight")
    print(f"已写 {args.out}")


if __name__ == "__main__":
    main()
