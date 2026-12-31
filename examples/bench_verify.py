#!/usr/bin/env python3
"""「整图 / 全切片 / 按需补跑」三策略对比 —— 回答「切片能不能只补一部分」。

背景（数字来自 docs/results.md 的拼图实验）：
    整图 640            召回 63.5%，71 ms
    2×2 全切片          召回 90.6%，298 ms   ← +27 个点，代价 4.2×
全切片的钱花在「连天空和地面也要重跑一遍」上。TiledVerifyBackend 的思路是：
整图先跑一次，只对「没被检出框覆盖」的格子二次切片，把 4.2× 压下来。

本脚本量三件事：召回、单帧耗时、以及实际补跑了几格（决定耗时）。
    python bench_verify.py --onnx ~/Projects/smoke_rknn/yolo11n_640_split.onnx \
        --meta ~/datasets/mosaic/mosaic_meta.json --covers 0.3,0.5,0.7
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2                                          # noqa: E402
import numpy as np                                  # noqa: E402

from bench_matrix import iou, log                    # noqa: E402
from detector_core import OnnxBackend, TiledBackend, TiledVerifyBackend  # noqa: E402


def run(backend, imgs, refs, iou_thr: float = 0.5) -> dict:
    """逐图推理 + 与基准贪心匹配；额外统计 verify 模式的补跑格数。"""
    n_ref = n_det = n_hit = 0
    times: list[float] = []
    tiles_used: list[int] = []
    tiles_total: list[int] = []
    for p in imgs:
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        t0 = time.perf_counter()
        got = backend.infer(bgr)
        times.append((time.perf_counter() - t0) * 1000)
        if hasattr(backend, "tiles_last"):
            tiles_used.append(backend.tiles_last)
            tiles_total.append(backend.planned_last)

        ref = refs.get(p.name, [])
        used: set[int] = set()
        for b in sorted(got, key=lambda x: x.score, reverse=True):
            best, bi = 0.0, -1
            for i, a in enumerate(ref):
                if i in used or a["cls"] != b.cls:
                    continue
                v = iou([b.x1, b.y1, b.x2, b.y2], a["box"])
                if v > best:
                    best, bi = v, i
            if bi >= 0 and best > iou_thr:
                used.add(bi)
        n_ref += len(ref)
        n_det += len(got)
        n_hit += len(used)

    out = {"n_img": len(times), "n_ref": n_ref, "n_det": n_det, "n_hit": n_hit,
           "recall": round(n_hit / max(n_ref, 1), 4),
           "ms_median": round(statistics.median(times), 1) if times else None}
    if tiles_used:
        out["tiles_avg"] = round(float(np.mean(tiles_used)), 2)
        out["tiles_total"] = int(tiles_total[0]) if tiles_total else None
        out["tiles_ratio"] = round(float(np.mean(tiles_used)) / max(tiles_total[0], 1), 3)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True, help="640 输入的 split onnx")
    ap.add_argument("--meta", required=True, help="mosaic_meta.json（含 mosaics 与 refs）")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--tile", type=int, default=2)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--iou", type=float, default=0.45)
    ap.add_argument("--covers", default="0.3,0.5,0.7", help="verify 模式的面积覆盖阈值，逗号分隔")
    ap.add_argument("--out", default="verify.json")
    args = ap.parse_args()

    meta = json.loads(Path(args.meta).expanduser().read_text(encoding="utf-8"))
    imgs = [Path(m["path"]) for m in meta["mosaics"]]
    refs = meta["refs"]
    log(f"拼图 {len(imgs)} 张，基准 {sum(len(v) for v in refs.values())} 框，conf={args.conf}")

    base = OnnxBackend(args.onnx, args.imgsz, args.conf, args.iou)
    rep: dict = {"imgsz": args.imgsz, "tile": args.tile, "overlap": args.overlap,
                 "n_img": len(imgs), "n_ref": sum(len(v) for v in refs.values()), "runs": {}}

    log("== ① 整图（基线）")
    rep["runs"]["single"] = run(base, imgs, refs)
    log(f"   召回 {rep['runs']['single']['recall']*100:.1f}%  {rep['runs']['single']['ms_median']} ms")

    log(f"== ② {args.tile}×{args.tile} 全切片")
    rep["runs"]["tiled"] = run(TiledBackend(base, args.tile, args.tile, args.overlap,
                                            args.conf, args.iou), imgs, refs)
    t = rep["runs"]["tiled"]
    log(f"   召回 {t['recall']*100:.1f}%  {t['ms_median']} ms")

    for c in [float(x) for x in args.covers.split(",") if x.strip()]:
        key = f"verify_{c:g}"
        log(f"== ③ 按需补跑 min_cover={c:g}")
        vb = TiledVerifyBackend(base, args.tile, args.tile, args.overlap, args.conf, args.iou, c)
        r = run(vb, imgs, refs)
        rep["runs"][key] = r
        log(f"   召回 {r['recall']*100:.1f}%  {r['ms_median']} ms"
            f"  补跑 {r['tiles_avg']}/{r['tiles_total']} 格（{r['tiles_ratio']*100:.0f}%）")

    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")

    # 人看的表
    L = ["| 策略 | 召回 | 单帧耗时 | 相对整图 | 补跑格数 |", "|---|---|---|---|---|"]
    s_ms = rep["runs"]["single"]["ms_median"]
    for k, label in (("single", "整图 640"),
                     ("tiled", f"{args.tile}×{args.tile} 全切片")):
        r = rep["runs"][k]
        L.append(f"| {label} | {r['recall']*100:.1f}% | {r['ms_median']:.0f} ms "
                 f"| {r['ms_median']/s_ms:.1f}× | — |")
    for k, r in rep["runs"].items():
        if not k.startswith("verify"):
            continue
        L.append(f"| 按需补跑 cover={k.split('_')[1]} | {r['recall']*100:.1f}% "
                 f"| {r['ms_median']:.0f} ms | {r['ms_median']/s_ms:.1f}× "
                 f"| {r['tiles_avg']}/{r['tiles_total']}（{r['tiles_ratio']*100:.0f}%） |")
    table = "\n".join(L)
    print()
    print(table)
    Path(args.out).with_suffix(".md").write_text(table + "\n", encoding="utf-8")
    log(f"写入 {args.out}")


if __name__ == "__main__":
    main()
