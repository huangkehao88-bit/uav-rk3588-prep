#!/usr/bin/env python3
"""板端延迟基准：一条命令回答「这个模型在 RK3588 上单帧多少 ms、多少 FPS、会不会热降频」。

板子到货第一天就跑这个，它填的是现在全仓库唯一空缺的数字（板端延迟）。

用法（板子上）：
    python3 bench_board.py --model ~/models/yolo11n_640_int8.rknn --images ~/datasets/test40
    python3 bench_board.py --model ... --tile 2          # 加测 2×2 切片的 4 片推理总耗时

用法（板子没到，先验证脚本本身跑得通）：
    python3 bench_board.py --mock --model yolo11n_640_split.onnx --images ~/datasets/test40 --loops 200

输出：终端表格 + `<json>` 文件（默认 bench_board.json）。

设计上刻意做成单文件、只依赖 numpy/opencv：拷贝到板子上就能跑，不依赖 uav_detector 包。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

PAD = 114  # letterbox 灰边，和训练时一致


# ----------------------------------------------------------------------------- 环境
def read_npu_state() -> dict:
    """读 NPU 频率与温度。读不到就返回 n/a —— 板子上路径可能不同，别因此崩掉。"""
    st: dict[str, object] = {"freq_mhz": None, "temp_c": None}

    cands = glob.glob("/sys/class/devfreq/*/name")
    for c in cands:
        try:
            name = Path(c).read_text().strip()
        except OSError:
            continue
        if "npu" in name.lower():
            f = Path(c).parent / "cur_freq"
            if f.exists():
                try:
                    st["freq_mhz"] = round(int(f.read_text().strip()) / 1e6, 1)
                except (OSError, ValueError):
                    pass
                break

    best = None
    for tz in glob.glob("/sys/class/thermal/thermal_zone*"):
        try:
            t = Path(tz, "type").read_text().strip().lower()
            v = int(Path(tz, "temp").read_text().strip()) / 1000.0
        except (OSError, ValueError):
            continue
        if any(k in t for k in ("soc", "bigcore", "littlecore", "center")):
            best = v if best is None else max(best, v)
    st["temp_c"] = None if best is None else round(best, 1)
    return st


# ----------------------------------------------------------------------------- 预处理
def letterbox(bgr: np.ndarray, size: int) -> np.ndarray:
    """等比缩放 + 灰边填充到 size×size，返回 BGR uint8 HWC。"""
    h, w = bgr.shape[:2]
    r = min(size / h, size / w)
    nh, nw = int(round(h * r)), int(round(w * r))
    resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), PAD, np.uint8)
    top, left = (size - nh) // 2, (size - nw) // 2
    canvas[top : top + nh, left : left + nw] = resized
    return canvas


def tiles_of(canvas: np.ndarray, tile: int, overlap: float = 0.2):
    """把 canvas 切成 tile×tile 片（带 overlap），每片再 letterbox 回原尺寸。"""
    h, w = canvas.shape[:2]
    th, tw = h / tile, w / tile
    oh, ow = th * overlap, tw * overlap
    out = []
    for i in range(tile):
        for j in range(tile):
            y0 = max(0, int(i * th - oh))
            y1 = min(h, int((i + 1) * th + oh))
            x0 = max(0, int(j * tw - ow))
            x1 = min(w, int((j + 1) * tw + ow))
            out.append(canvas[y0:y1, x0:x1])
    return out


# ----------------------------------------------------------------------------- 后端
class RknnBackend:
    """rknn_toolkit_lite2。输入约定与 onnx2rknn.py 一致：BGR uint8 HWC，模型内做 /255。"""

    name = "rknnlite"

    def __init__(self, model: str, core_mask: str = "0_1_2"):
        from rknnlite.api import RKNNLite  # 只在这条路径上 import，mock 模式不需要

        self.rknn = RKNNLite()
        if self.rknn.load_rknn(model) != 0:
            sys.exit(f"!! load_rknn 失败：{model}")
        mask = 0
        for part in core_mask.split("_"):
            mask |= {0: RKNNLite.NPU_CORE_0, 1: RKNNLite.NPU_CORE_1, 2: RKNNLite.NPU_CORE_2}[int(part)]
        if self.rknn.init_runtime(core_mask=mask) != 0:
            sys.exit("!! init_runtime 失败（换 core_mask 或看 dmesg 里 NPU 驱动版本）")

    def infer(self, bgr: np.ndarray) -> None:
        self.rknn.inference(inputs=[np.ascontiguousarray(bgr[:, :, ::-1])])


class OnnxMockBackend:
    """没板子时的替身：同样的接口，跑在 CPU 上，只用来验证脚本逻辑和产出表格格式。"""

    name = "onnx-cpu(mock)"

    def __init__(self, model: str, imgsz: int):
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = os.cpu_count() or 4
        self.sess = ort.InferenceSession(model, so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.imgsz = imgsz

    def infer(self, bgr: np.ndarray) -> None:
        x = bgr[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        self.sess.run(None, {self.inp: x})


# ----------------------------------------------------------------------------- 计时
def stats(ms: list[float]) -> dict:
    s = sorted(ms)
    n = len(s)
    return {
        "n": n,
        "median": round(statistics.median(s), 2),
        "mean": round(statistics.fmean(s), 2),
        "p95": round(s[min(n - 1, int(n * 0.95))], 2),
        "min": round(s[0], 2),
        "max": round(s[-1], 2),
        "fps": round(1000.0 / statistics.median(s), 1) if statistics.median(s) > 0 else None,
    }


def bench(backend, src: np.ndarray, imgsz: int, loops: int, warmup: int, tile: int) -> dict:
    """src 是**原始图**（未 letterbox）：这样预处理耗时才量得准。

    tile>1 时切片是从「已 letterbox 到 imgsz 的整图」上切的——和 detector 里的切片语义一致。
    """
    canvas = letterbox(src, imgsz)

    def make_inputs():
        """每轮重新算一遍预处理，这样"预处理耗时"里包含真实成本。"""
        if tile <= 1:
            return [letterbox(src, imgsz)]
        return [letterbox(t, imgsz) for t in tiles_of(canvas, tile)]

    warm = make_inputs()
    for _ in range(warmup):  # 预热：第一次调用会触发 NPU 上电/权重载入，不能算进延迟
        for f in warm:
            backend.infer(f)

    pre_ms: list[float] = []
    inf_ms: list[float] = []
    for _ in range(loops):
        t0 = time.perf_counter()
        frames = make_inputs()
        t1 = time.perf_counter()
        for f in frames:
            backend.infer(f)
        t2 = time.perf_counter()
        pre_ms.append((t1 - t0) * 1000)
        inf_ms.append((t2 - t1) * 1000)

    return {
        "tiles": max(1, tile * tile),
        "preprocess": stats(pre_ms),
        "infer": stats(inf_ms),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="RK3588 板端延迟基准")
    ap.add_argument("--model", required=True, help=".rknn（板端）或 .onnx（--mock）")
    ap.add_argument("--images", help="图片目录，取第一张做重复计时（预处理结果缓存后复用）")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--loops", type=int, default=1000, help="计时循环次数（默认 1000 帧）")
    ap.add_argument("--warmup", type=int, default=20)
    ap.add_argument("--tile", type=int, default=1, help="2 = 额外测 2×2 切片（4 片推理总耗时）")
    ap.add_argument("--core-mask", default="0_1_2", help="NPU 核：0_1_2 三核 / 0 单核")
    ap.add_argument("--mock", action="store_true", help="没板子时用 onnxruntime 跑，验证脚本本身")
    ap.add_argument("--json", default="bench_board.json")
    args = ap.parse_args()

    # 输入图：优先用 --images 里的第一张，否则造一张灰图（也能测延迟）
    bgr = None
    if args.images:
        exts = ("*.jpg", "*.jpeg", "*.png", "*.bmp")
        files: list[str] = []
        for e in exts:
            files += glob.glob(os.path.join(args.images, e))
        if files:
            bgr = cv2.imread(sorted(files)[0])
            print(f"[输入] {sorted(files)[0]}  {bgr.shape[1]}×{bgr.shape[0]}")
    if bgr is None:
        bgr = np.full((int(args.imgsz * 0.75), args.imgsz, 3), 128, np.uint8)
        print(f"[输入] 合成图 {bgr.shape[1]}×{bgr.shape[0]}（没给 --images）")

    canvas = letterbox(bgr, args.imgsz)
    backend = OnnxMockBackend(args.model, args.imgsz) if args.mock else RknnBackend(args.model, args.core_mask)

    size_mb = round(Path(args.model).stat().st_size / 1024 / 1024, 3)
    before = read_npu_state()
    print(
        f"[配置] backend={backend.name}  model={Path(args.model).name}（{size_mb} MB）"
        f"  imgsz={args.imgsz}  loops={args.loops}  warmup={args.warmup}  tile={args.tile}"
    )
    print(
        f"[起始] NPU {before['freq_mhz'] or 'n/a'} MHz  温度 {before['temp_c'] if before['temp_c'] is not None else 'n/a'} ℃"
    )

    result = bench(backend, bgr, args.imgsz, args.loops, args.warmup, args.tile)
    after = read_npu_state()

    inf = result["infer"]
    pre = result["preprocess"]
    total = round(inf["median"] + pre["median"], 2)
    print("")
    print(f"{'阶段':<14}{'中位':>9}{'均值':>9}{'p95':>9}{'FPS(按中位)':>14}")
    print(f"{'预处理':<14}{pre['median']:>9.2f}{pre['mean']:>9.2f}{pre['p95']:>9.2f}{'—':>14}")
    print(f"{'推理':<14}{inf['median']:>9.2f}{inf['mean']:>9.2f}{inf['p95']:>9.2f}{inf['fps']:>14}")
    print(f"{'合计':<14}{total:>9.2f}{'—':>9}{'—':>9}{round(1000.0 / total, 1) if total else '—':>14}")
    print("")
    print(
        f"[结束] NPU {after['freq_mhz'] or 'n/a'} MHz  温度 "
        f"{after['temp_c'] if after['temp_c'] is not None else 'n/a'} ℃"
        + (
            f"  （升温 {round(after['temp_c'] - before['temp_c'], 1)} ℃ 才算真实；"
            f"如果跑完温度不涨，多半是没测到 sensor）"
            if after["temp_c"] is not None and before["temp_c"] is not None
            else ""
        )
    )
    if inf["max"] > inf["median"] * 1.5 and not args.mock:
        print(f"[警告] 最大 {inf['max']:.1f} ms 是中位数的 {inf['max'] / inf['median']:.1f} 倍，可能有热降频或抢核")
    if args.mock:
        print("[提示] 这是 mock（CPU 上跑的替身），数字只能验证脚本逻辑，不能当板端数据引用")

    out = {
        "model": str(Path(args.model).resolve()),
        "size_mb": size_mb,
        "backend": backend.name,
        "imgsz": args.imgsz,
        "loops": args.loops,
        "warmup": args.warmup,
        "tile": args.tile,
        "npu_before": before,
        "npu_after": after,
        **result,
        "total_median_ms": total,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "host": os.uname().nodename if hasattr(os, "uname") else "",
    }
    Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n[json] {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
