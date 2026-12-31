#!/usr/bin/env python3
"""ONNX → RKNN 转换 + 模拟器验证，把该记的数字一次打全。

需要：rknn-toolkit2、onnx、onnxruntime、numpy、opencv（见 scripts/30-rknn.sh）

例：
    # 1) 只转，不量化（最快，先验证图能不能转）
    python onnx2rknn.py --onnx yolo11n.onnx --out yolo11n.rknn --no-quant

    # 2) INT8 + 模拟器 + 精度比对（随机输入看量纲，真实图看余弦，框级看掉不掉框）
    python onnx2rknn.py --onnx yolo11n.onnx --out yolo11n_int8.rknn \
        --calib ~/datasets/calib_yolo --sim --compare \
        --compare-imgs ~/datasets/coco8/images/val --det-compare

    # 3) YOLO11 + toolkit 2.5.0：conv/attention 融合规则会崩，加这个绕过
    python onnx2rknn.py ... --disable-rules seperate_conv_rs_split,fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa

注意：`--sim` 的延迟来自 CPU 模拟，**不能当板端延迟报**，只能看相对量级。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def collect_imgs(spec: str) -> list[Path]:
    out: list[Path] = []
    for item in spec.split(","):
        p = Path(item).expanduser()
        if p.is_dir():
            out += sorted(x for x in p.rglob("*") if x.suffix.lower() in IMG_EXT)
        elif p.is_file():
            out.append(p)
    return out


def write_calib_list(calib: Path, out_txt: Path, limit: int) -> Path:
    """把图片目录写成 RKNN 要的 dataset.txt（一行一个绝对路径）。"""
    if calib.is_file():
        return calib
    imgs = sorted(p for p in calib.rglob("*") if p.suffix.lower() in IMG_EXT)[:limit]
    if not imgs:
        sys.exit(f"!! {calib} 下没有图片（支持 {'/'.join(sorted(IMG_EXT))}）")
    out_txt.write_text("\n".join(str(p.resolve()) for p in imgs) + "\n", encoding="utf-8")
    log(f"校准集：{len(imgs)} 张 → {out_txt}")
    return out_txt


def onnx_input_shape(onnx_path: Path) -> tuple[int, ...]:
    import onnx

    m = onnx.load(str(onnx_path))
    dims = [d.dim_value for d in m.graph.input[0].type.tensor_type.shape.dim]
    if any(d <= 0 for d in dims):        # 动态轴，退回 YOLO 常见配置
        log(f"输入是动态形状 {dims}，按 (1,3,640,640) 处理")
        return (1, 3, 640, 640)
    return tuple(dims)


def parse_triple(s: str) -> list[list[float]]:
    vals = [float(x) for x in s.replace(" ", "").split(",")]
    if len(vals) != 3:
        sys.exit(f"!! 需要 3 个数，收到 {s}")
    return [vals]


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.ravel().astype(np.float64), b.ravel().astype(np.float64)
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1e-12
    return float(a @ b / denom)


def det_compare(rknn, onnx_path: Path, paths: list[Path], imgsz: int,
                mean: list[list[float]], std: list[list[float]],
                iou_thr: float = 0.45) -> dict:
    """框级对拍：INT8 和 fp32 各跑一遍后处理，看框掉没掉、位置偏没偏。

    只看余弦是不够的——余弦 0.999 也可能把低分框压到阈值以下。
    这里跑两档阈值（0.35 / 0.25）并统计分数偏移：如果低阈值下框又回来了，
    说明是「量化把分数压低了几厘」而不是「框算错了」，板端把阈值下调即可。
    """
    import cv2
    import onnxruntime as ort

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from detector_core import letterbox, merge_outputs, postprocess_yolo, _iou

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    iname = sess.get_inputs()[0].name
    mv, sv = np.array(mean[0], np.float32), np.array(std[0], np.float32)

    # 先各自跑一遍推理（原图），再按不同阈值做后处理，避免重复推理
    cache = []
    for p in paths[:20]:
        bgr = cv2.imread(str(p))
        if bgr is None:
            continue
        h, w = bgr.shape[:2]
        canvas, r, left, top = letterbox(bgr, imgsz)
        xf = ((canvas[:, :, ::-1].astype(np.float32) - mv) / sv).transpose(2, 0, 1)[None]
        ref = merge_outputs(sess.run(None, {iname: xf}))
        got = merge_outputs(rknn.inference(inputs=[np.ascontiguousarray(canvas[:, :, ::-1])]))
        cache.append((p.name, ref, got, r, left, top, w, h))

    res = {"n_img": len(cache)}
    for conf in (0.35, 0.25):
        tot_ref = tot_q = tot_hit = 0
        ious: list[float] = []
        dscores: list[float] = []
        for name, ref_o, got_o, r, left, top, w, h in cache:
            ref = postprocess_yolo(ref_o, r, left, top, w, h, conf, iou_thr)
            got = postprocess_yolo(got_o, r, left, top, w, h, conf, iou_thr)
            used, hit = set(), []
            for b in got:
                best, bi = 0.0, -1
                for i, a in enumerate(ref):
                    if i in used or a.cls != b.cls:
                        continue
                    v = _iou(np.array([b.x1, b.y1, b.x2, b.y2]),
                             np.array([a.x1, a.y1, a.x2, a.y2]))
                    if v > best:
                        best, bi = v, i
                if bi >= 0 and best > 0.5:
                    used.add(bi)
                    hit.append(best)
                    dscores.append(b.score - ref[bi].score)
            tot_ref += len(ref)
            tot_q += len(got)
            tot_hit += len(hit)
            ious += hit
        keep = tot_hit / max(tot_ref, 1)
        tag = f"conf>={conf}"
        res[f"conf_{conf}"] = {"fp32": tot_ref, "int8": tot_q, "matched": tot_hit,
                              "recall_keep": round(keep, 4),
                              "iou_mean": round(float(np.mean(ious)), 4) if ious else None}
        log(f"  [{tag}] fp32 {tot_ref} 框 / INT8 {tot_q} 框 / 匹配 {tot_hit} "
            f"| 召回保持 {keep*100:.1f}%"
            + (f" | IoU {np.mean(ious):.3f}" if ious else "")
            + (f" | 分数偏移 {np.mean(dscores):+.3f}" if dscores else ""))

    lo = res.get("conf_0.25", {}).get("recall_keep", 0)
    hi = res.get("conf_0.35", {}).get("recall_keep", 0)
    if lo - hi > 0.05:
        log(f"-> 低阈值下召回从 {hi*100:.1f}% 回到 {lo*100:.1f}%：属于分数被量化压低，"
            f"板端把 conf 阈值下调即可，不是框算错")
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="ONNX → RKNN 转换与模拟器验证")
    ap.add_argument("--onnx", required=True, help="输入 onnx 路径")
    ap.add_argument("--out", default=None, help="输出 rknn 路径（默认同名 _<platform>.rknn）")
    ap.add_argument("--platform", default="rk3588",
                    help="rk3588 | rk3576 | rk3568 | rk3566 | rk3562 | rv1106 …")
    ap.add_argument("--calib", default=None, help="校准集：图片目录或 dataset.txt")
    ap.add_argument("--calib-limit", type=int, default=50)
    ap.add_argument("--no-quant", action="store_true", help="不做量化（float 模型）")
    ap.add_argument("--mean", default="0,0,0", help='mean_values，如 "0,0,0"；已归一化过就保持 0')
    ap.add_argument("--std", default="255,255,255", help='std_values，如 "255,255,255"')
    ap.add_argument("--sim", action="store_true", help="转换后在模拟器里跑推理并计时")
    ap.add_argument("--perf", action="store_true", help="打印逐层耗时（模拟器，仅相对量级）")
    ap.add_argument("--compare", action="store_true", help="与 onnxruntime fp32 输出比余弦相似度")
    ap.add_argument("--compare-imgs", default=None,
                    help="用真实图片（目录或文件，可逗号分隔）比 fp32 vs INT8 余弦——"
                         "随机噪声只有「量纲对不对」的意义，精度要拿真图看")
    ap.add_argument("--det-compare", action="store_true",
                    help="框级对拍：INT8 与 fp32 各跑后处理，看掉不掉框（需 --compare-imgs）")
    ap.add_argument("--repeat", type=int, default=20, help="模拟器计时重复次数")
    ap.add_argument("--dry-calib", action="store_true", help="只生成校准集清单后退出")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--opt-level", type=int, default=3,
                    help="优化等级 0-3。某些 YOLO 图在 3 会崩在 conv 融合规则里，降到 0/1 可绕过")
    ap.add_argument("--disable-rules", default=None,
                    help="跳过指定优化规则（逗号分隔）。YOLO11 + toolkit 2.5.0 遇到 "
                         "conv.py / matmul.py IndexError 时用 "
                         "seperate_conv_rs_split,fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa 绕过")
    args = ap.parse_args()

    onnx_path = Path(args.onnx).expanduser().resolve()
    if not onnx_path.exists():
        sys.exit(f"!! 找不到 {onnx_path}")
    out_path = Path(args.out).expanduser().resolve() if args.out else \
        onnx_path.with_name(f"{onnx_path.stem}_{args.platform}.rknn")
    quant = not args.no_quant

    calib_txt = None
    if args.calib:
        calib_txt = write_calib_list(Path(args.calib).expanduser(),
                                     Path.cwd() / "calib_dataset.txt", args.calib_limit)
        if args.dry_calib:
            log("只生成校准集清单，退出")
            return
    if quant and calib_txt is None:
        sys.exit("!! 量化必须给 --calib（20–100 张真实场景图），或加 --no-quant")

    in_shape = onnx_input_shape(onnx_path)
    log(f"ONNX {onnx_path.name} 输入 {in_shape} | 平台 {args.platform} | "
        f"量化 {'INT8' if quant else '关闭'}")

    from rknn.api import RKNN

    rknn = RKNN(verbose=args.verbose)
    cfg = dict(
        mean_values=parse_triple(args.mean),
        std_values=parse_triple(args.std),
        target_platform=args.platform,
        quantized_dtype="asymmetric_quantized-8",
        optimization_level=args.opt_level,
    )
    if args.disable_rules:
        cfg["disable_rules"] = [s.strip() for s in args.disable_rules.split(",") if s.strip()]
        log(f"跳过优化规则：{cfg['disable_rules']}")
    try:
        rknn.config(**cfg)
    except TypeError as e:                      # 老版本 toolkit 不认 disable_rules
        if "disable_rules" in cfg:
            log(f"！！当前 toolkit 不支持 disable_rules（{e}），去掉重试")
            cfg.pop("disable_rules")
            rknn.config(**cfg)
        else:
            raise

    if rknn.load_onnx(model=str(onnx_path)) != 0:
        sys.exit("!! load_onnx 失败（看上面日志，常见是 opset 太新或算子不支持）")
    if rknn.build(do_quantization=quant,
                  dataset=str(calib_txt) if quant else None) != 0:
        sys.exit("!! build 失败（量化失败先换校准集，再考虑 --no-quant 验证图能否构建）")
    if rknn.export_rknn(str(out_path)) != 0:
        sys.exit("!! export_rknn 失败")

    size_mb = out_path.stat().st_size / 1024 / 1024
    log(f"导出 {out_path}  {size_mb:.2f} MB")

    report = {"onnx": onnx_path.name, "rknn": out_path.name, "platform": args.platform,
              "quantized": quant, "size_mb": round(size_mb, 3), "input_shape": list(in_shape)}

    if args.sim or args.perf or args.compare or args.det_compare:
        if rknn.init_runtime() != 0:
            sys.exit("!! init_runtime 失败（模拟器初始化异常）")

        rng = np.random.default_rng(0)
        n, c, h, w = in_shape
        x = rng.integers(0, 256, size=(n, h, w, c), dtype=np.uint8)   # NHWC uint8

        outs = rknn.inference(inputs=[x])
        log(f"模拟器推理输出：{len(outs)} 个张量，形状 {[tuple(o.shape) for o in outs]}")

        t0 = time.perf_counter()
        for _ in range(args.repeat):
            rknn.inference(inputs=[x])
        sim_ms = (time.perf_counter() - t0) / args.repeat * 1000
        report["sim_ms"] = round(sim_ms, 2)
        log(f"模拟器单次推理 {sim_ms:.2f} ms（{args.repeat} 次均值）—— 不可当板端延迟")

        if args.perf:
            log("逐层耗时（模拟器，看相对占比找瓶颈，绝对值别引用）")
            rknn.eval_perf(is_print=True)

        if args.compare:
            import onnxruntime as ort

            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from detector_core import merge_outputs

            sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
            name = sess.get_inputs()[0].name
            xf = (x.astype(np.float32) - np.array(parse_triple(args.mean)[0], np.float32)) / \
                 np.array(parse_triple(args.std)[0], np.float32)
            ref = sess.run(None, {name: xf.transpose(0, 3, 1, 2)})   # NCHW
            # 模型输出可能被拆成「框 / 分数」两个张量（INT8 必需），先拼回再比
            ref_m = merge_outputs(ref)
            out_m = merge_outputs(outs)
            c = cosine(ref_m, out_m)
            report["cosine_vs_fp32"] = round(c, 6)
            log(f"与 onnxruntime fp32 的余弦相似度（随机输入，整体）：{c:.5f}")
            if c < 0.98:
                log("!! 低于 0.98，量化误差偏大：查 mean/std、RGB2BGR、校准集代表性")

        if args.compare_imgs:
            import cv2
            import onnxruntime as ort

            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from detector_core import letterbox, merge_outputs

            cand = collect_imgs(args.compare_imgs)
            if not cand:
                log("!! --compare-imgs 没找到图片，跳过")
            else:
                _, _, ih, iw = in_shape
                sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
                name = sess.get_inputs()[0].name
                mean_v = np.array(parse_triple(args.mean)[0], np.float32)
                std_v = np.array(parse_triple(args.std)[0], np.float32)
                cs = []
                for p in cand[:20]:
                    bgr = cv2.imread(str(p))
                    if bgr is None:
                        continue
                    canvas, _, _, _ = letterbox(bgr, ih)          # 与节点同一套预处理
                    rgb = canvas[:, :, ::-1].astype(np.float32)
                    xf = ((rgb - mean_v) / std_v).transpose(2, 0, 1)[None]
                    ref = merge_outputs(sess.run(None, {name: xf}))
                    out = merge_outputs(rknn.inference(inputs=[np.ascontiguousarray(canvas[:, :, ::-1])]))
                    cs.append(cosine(ref, out))
                if cs:
                    report["cosine_real_imgs"] = {"n": len(cs), "mean": round(float(np.mean(cs)), 6),
                                                  "min": round(float(np.min(cs)), 6)}
                    log(f"真实图 {len(cs)} 张：余弦 均值 {np.mean(cs):.5f} / 最小 {np.min(cs):.5f}")
                    if np.min(cs) < 0.98:
                        log("!! 有图低于 0.98：优先换更接近实拍场景的校准集")

                if args.det_compare:
                    log("框级对拍（INT8 vs fp32，IoU>0.5 且同类算命中）")
                    report["det_compare"] = det_compare(
                        rknn, onnx_path, cand, ih,
                        parse_triple(args.mean), parse_triple(args.std))

        rknn.release()

    print("\n===== 本次结果（可直接贴进 docs/results.md）=====")
    for k, v in report.items():
        print(f"  {k:20s} {v}")
    print("\n下一步：板子到手后把该文件 scp 上去，用 rknn-toolkit-lite2 或 C++ demo 测真实延迟。")


if __name__ == "__main__":
    main()
