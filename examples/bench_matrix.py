#!/usr/bin/env python3
"""分辨率消融 + 小目标（拼图）实验，一次跑完给出「板端该选什么输入」的结论。

必须在 rknn venv 里跑（需要 rknn-toolkit2 + onnxruntime + opencv）。
前置：make_ref.py 已经跑过（拿到 refs.json 与各分辨率 ONNX）。

跑法（一般由 scripts/60-bench-matrix.sh 串起来）：
    python bench_matrix.py --onnx-dir ~/Projects/smoke_rknn --stem yolo11n \
        --test ~/datasets/test40 --ref refs.json --calib ~/datasets/calib40 \
        --mosaic-meta ~/datasets/mosaic/mosaic_meta.json --out bench.json --md bench.md

两组实验：
  A. 分辨率消融：640/512/416/320 × {fp32, INT8}，看降分辨率掉多少召回；
  B. 小目标：2×2 拼图（1280×960）上做「整图一次推理」vs「2×2 切片推理」，
     量化切片到底能捞回多少目标、代价是多少倍耗时。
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detector_core import (Box, OnnxBackend, TiledBackend, letterbox,  # noqa: E402
                           merge_outputs, postprocess_yolo)

IMG_EXT = {".jpg", ".jpeg", ".png"}
DISABLE_RULES = ["seperate_conv_rs_split",
                 "fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa"]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def list_imgs(d: Path) -> list[Path]:
    return sorted(p for p in d.rglob("*") if p.suffix.lower() in IMG_EXT)


def iou(a: list[float], b: list[float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / max(ua, 1e-9)


class SimBackend:
    """RKNN 模拟器后端：接口与板端 RknnBackend 一致，只是走 toolkit 的 CPU 模拟。"""

    def __init__(self, rknn, imgsz: int, conf: float = 0.25, iou: float = 0.45):
        self.rknn, self.imgsz, self.conf, self.iou = rknn, imgsz, conf, iou

    def infer(self, bgr: np.ndarray) -> list[Box]:
        canvas, r, left, top = letterbox(bgr, self.imgsz)
        x = np.ascontiguousarray(canvas[:, :, ::-1])[None]
        outs = self.rknn.inference(inputs=[x])
        return postprocess_yolo(merge_outputs(outs), r, left, top,
                                bgr.shape[1], bgr.shape[0], self.conf, self.iou)


def evaluate(backend, imgs: list[Path], refs: dict[str, list[dict]], iou_thr: float = 0.5) -> dict:
    """逐图推理 + 与基准贪心匹配（同类、IoU>thr 算命中）。"""
    n_ref = n_det = n_hit = 0
    ious: list[float] = []
    ds: list[float] = []
    times: list[float] = []
    for p in imgs:
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        t0 = time.perf_counter()
        got = backend.infer(bgr)
        times.append((time.perf_counter() - t0) * 1000)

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
                ious.append(best)
                ds.append(b.score - ref[bi]["score"])
        n_ref += len(ref)
        n_det += len(got)
        n_hit += len(used)

    return {"n_img": len(times), "n_ref": n_ref, "n_det": n_det, "n_hit": n_hit,
            "recall": round(n_hit / max(n_ref, 1), 4),
            "hit_rate": round(n_hit / max(n_det, 1), 4),
            "iou_mean": round(float(np.mean(ious)), 4) if ious else None,
            "dscore": round(float(np.mean(ds)), 4) if ds else None,
            "ms_median": round(statistics.median(times), 1) if times else None}


def build_rknn(onnx_path: Path, out_path: Path, calib_txt: Path | None, quant: bool = True):
    from rknn.api import RKNN

    rknn = RKNN(verbose=False)
    rknn.config(mean_values=[[0, 0, 0]], std_values=[[255, 255, 255]],
                target_platform="rk3588", quantized_dtype="asymmetric_quantized-8",
                optimization_level=3, disable_rules=DISABLE_RULES)
    assert rknn.load_onnx(model=str(onnx_path)) == 0, "load_onnx 失败"
    assert rknn.build(do_quantization=quant,
                      dataset=str(calib_txt) if quant else None) == 0, "build 失败"
    assert rknn.export_rknn(str(out_path)) == 0, "export_rknn 失败"
    assert rknn.init_runtime() == 0, "init_runtime 失败"
    return rknn


def write_calib(calib_dir: Path, limit: int, dst: Path) -> Path:
    imgs = list_imgs(calib_dir)[:limit]
    dst.write_text("\n".join(str(p.resolve()) for p in imgs) + "\n", encoding="utf-8")
    log(f"校准集 {len(imgs)} 张 → {dst.name}")
    return dst


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx-dir", required=True)
    ap.add_argument("--stem", default="yolo11n")
    ap.add_argument("--test", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--calib", required=True)
    ap.add_argument("--calib-limit", type=int, default=40, help="40 张足够；128 张不会更好（已实测一样）")
    ap.add_argument("--imgsz-list", default="640,512,416,320")
    ap.add_argument("--dtypes", default="int8,fp",
                    help="构建哪些 RKNN：int8（量化）、fp（不量化浮点，用来分离转换损失与量化损失）")
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--iou", type=float, default=0.45)
    ap.add_argument("--mosaic-meta", default=None)
    ap.add_argument("--tile", type=int, default=2)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--out", default="bench.json")
    ap.add_argument("--md", default=None)
    args = ap.parse_args()

    onnx_dir = Path(args.onnx_dir).expanduser()
    test_dir = Path(args.test).expanduser()
    imgs = list_imgs(test_dir)
    refs = json.loads(Path(args.ref).expanduser().read_text(encoding="utf-8"))
    calib_txt = write_calib(Path(args.calib).expanduser(), args.calib_limit,
                            onnx_dir / "calib_bench.txt")
    sizes = [int(s) for s in args.imgsz_list.split(",") if s.strip()]

    report: dict = {"conf": args.conf, "iou": args.iou, "n_test_img": len(imgs),
                    "n_ref_box": sum(len(v) for v in refs.values()),
                    "resolution": [], "mosaic": {}}

    # ---------- A. 分辨率消融 ----------
    # dtypes：fp = 不量化的 RKNN（浮点，等价于"只转图不量化"的上限）；
    # int8 = 量化模型。两个都跑，才能把"转换本身的损失"和"量化带来的损失"分开。
    dtypes = [d.strip() for d in args.dtypes.split(",") if d.strip()]
    for s in sizes:
        onnx_split = onnx_dir / f"{args.stem}_{s}_split.onnx"
        if not onnx_split.exists():
            log(f"!! 缺 {onnx_split.name}，跳过 {s}")
            continue
        r = {"imgsz": s}
        r["fp32"] = evaluate(OnnxBackend(str(onnx_split), s, args.conf, args.iou), imgs, refs)

        if "fp" in dtypes:
            fp_path = onnx_dir / f"{args.stem}_{s}_rknnfp.rknn"
            log(f"== {s}：构建浮点 RKNN（不量化）")
            t0 = time.perf_counter()
            rknn = build_rknn(onnx_split, fp_path, None, quant=False)
            log(f"   构建 {time.perf_counter()-t0:.0f}s，{fp_path.stat().st_size/1024/1024:.2f} MB")
            r["rknn_fp"] = evaluate(SimBackend(rknn, s, args.conf, args.iou), imgs, refs)
            r["rknn_fp"]["size_mb"] = round(fp_path.stat().st_size / 1024 / 1024, 3)
            log(f"   浮点 RKNN 召回 {r['rknn_fp']['recall']*100:.1f}%")
            rknn.release()

        rknn_path = onnx_dir / f"{args.stem}_{s}_int8.rknn"
        log(f"== {s}：构建 INT8 模型（校准 {args.calib_limit} 张）")
        t0 = time.perf_counter()
        rknn = build_rknn(onnx_split, rknn_path, calib_txt, quant=True)
        build_s = time.perf_counter() - t0
        log(f"   构建 {build_s:.0f}s，{rknn_path.stat().st_size/1024/1024:.2f} MB")

        r.update({"size_mb": round(rknn_path.stat().st_size / 1024 / 1024, 3),
                  "build_s": round(build_s, 1)})
        r["int8"] = evaluate(SimBackend(rknn, s, args.conf, args.iou), imgs, refs)
        log(f"   fp32 召回 {r['fp32']['recall']*100:.1f}% / {r['fp32']['ms_median']} ms"
            f" | INT8 召回 {r['int8']['recall']*100:.1f}% / {r['int8']['ms_median']} ms(模拟器)")
        report["resolution"].append(r)
        rknn.release()

    # ---------- B. 拼图（广域航拍）+ 切片推理 ----------
    if args.mosaic_meta:
        meta = json.loads(Path(args.mosaic_meta).expanduser().read_text(encoding="utf-8"))
        mosaics = [Path(m["path"]) for m in meta["mosaics"]]
        mrefs = meta["refs"]
        log(f"== 拼图实验：{len(mosaics)} 张 1280×960，基准 {sum(len(v) for v in mrefs.values())} 框")

        s = max(sizes)
        onnx_split = onnx_dir / f"{args.stem}_{s}_split.onnx"
        rknn_path = onnx_dir / f"{args.stem}_{s}_int8.rknn"
        rknn = build_rknn(onnx_split, rknn_path, calib_txt)

        base_fp32 = OnnxBackend(str(onnx_split), s, args.conf, args.iou)
        base_int8 = SimBackend(rknn, s, args.conf, args.iou)
        report["mosaic"] = {
            "imgsz": s, "n_img": len(mosaics), "n_ref": sum(len(v) for v in mrefs.values()),
            "single_fp32": evaluate(base_fp32, mosaics, mrefs),
            "single_int8": evaluate(base_int8, mosaics, mrefs),
            "tiled_fp32": evaluate(TiledBackend(base_fp32, args.tile, args.tile, args.overlap,
                                                args.conf, args.iou), mosaics, mrefs),
            "tiled_int8": evaluate(TiledBackend(base_int8, args.tile, args.tile, args.overlap,
                                                args.conf, args.iou), mosaics, mrefs),
        }
        for k in ("single_fp32", "single_int8", "tiled_fp32", "tiled_int8"):
            v = report["mosaic"][k]
            log(f"   {k:12s} 召回 {v['recall']*100:5.1f}%  命中率 {v['hit_rate']*100:5.1f}%"
                f"  {v['ms_median']:7.1f} ms")
        rknn.release()

    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"结果写入 {args.out}")

    if args.md:
        Path(args.md).write_text(markdown(report), encoding="utf-8")
        log(f"表格写入 {args.md}")


def markdown(rep: dict) -> str:
    has_fp = any("rknn_fp" in r for r in rep["resolution"])
    L = [
        f"测试集 {rep['n_test_img']} 张，基准 {rep['n_ref_box']} 个框"
        f"（官方 predict imgsz=640、conf>={rep['conf']}），`recall` = 命中 / 基准框数。",
        "",
    ]
    if has_fp:
        L += ["| 输入 | FP32 ONNX 召回 | FP32 ONNX 耗时 | 浮点 RKNN 召回 | 浮点 RKNN 体积 "
              "| INT8 召回 | INT8 体积 | 量化损失（INT8−浮点） |",
              "|---|---|---|---|---|---|---|---|"]
        for r in rep["resolution"]:
            fp = r.get("rknn_fp", {})
            L.append(f"| {r['imgsz']} | {r['fp32']['recall']*100:.1f}% | {r['fp32']['ms_median']:.0f} ms "
                     f"| {fp.get('recall', 0)*100:.1f}% | {fp.get('size_mb', 0):.2f} MB "
                     f"| {r['int8']['recall']*100:.1f}% | {r['size_mb']:.2f} MB "
                     f"| {(r['int8']['recall']-fp.get('recall', 0))*100:+.1f} pt |")
    else:
        L += ["| 输入 | 模型大小 | fp32 召回 | fp32 耗时 | INT8 召回 | INT8 耗时(模拟器) | INT8 分数偏移 |",
              "|---|---|---|---|---|---|---|"]
        for r in rep["resolution"]:
            L.append(f"| {r['imgsz']} | {r['size_mb']:.2f} MB "
                     f"| {r['fp32']['recall']*100:.1f}% | {r['fp32']['ms_median']:.0f} ms "
                     f"| {r['int8']['recall']*100:.1f}% | {r['int8']['ms_median']:.0f} ms "
                     f"| {r['int8']['dscore']:+.3f} |")
    m = rep.get("mosaic")
    if m:
        L += ["", f"拼图实验（{m['n_img']} 张 {m['imgsz']} 输入，基准 {m['n_ref']} 框，"
                  "目标像素不变、画面变大 → 模拟广域航拍的小目标）：", "",
              "| 配置 | 召回 | 命中率 | 单帧耗时 |", "|---|---|---|---|"]
        name = {"single_fp32": "整图 fp32", "single_int8": "整图 INT8",
                "tiled_fp32": f"{m['imgsz']} 切片 fp32", "tiled_int8": f"{m['imgsz']} 切片 INT8"}
        for k, v in m.items():
            if k in name:
                L.append(f"| {name[k]} | {v['recall']*100:.1f}% | {v['hit_rate']*100:.1f}% "
                         f"| {v['ms_median']:.0f} ms |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
