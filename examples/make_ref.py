#!/usr/bin/env python3
"""生成基准结果 + 多分辨率 ONNX 导出（在 yolo venv 里跑，需要 ultralytics）。

做两件事：
1. 用官方 predict（imgsz=640, conf 0.25）在测试图上出「上界结果」，当后面所有配置的参照。
   选官方 predict 当参照而不是自己的 fp32 流水线，是为了避免「自己和自己比永远 100%」。
2. 导出 640/512/416/320 四个分辨率的 ONNX，供 bench_matrix.py 做分辨率消融。
3. 把测试图 2×2 拼成大图，模拟「广域航拍」：单张 640×480 拼成 1280×960，
   整图压到 640 后每个目标只剩一半像素——用它量化小目标掉检和切片推理的收益。

    python make_ref.py --weights ~/Projects/smoke_rknn/yolo11n.pt \
        --test ~/datasets/test40 --mosaic-dir ~/datasets/mosaic \
        --out-dir ~/Projects/smoke_rknn --ref refs.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def list_imgs(d: Path) -> list[Path]:
    return sorted(p for p in d.rglob("*") if p.suffix.lower() in IMG_EXT)


def boxes_of(model, img: Path, imgsz: int, conf: float, iou: float) -> list[dict]:
    r = model.predict(str(img), imgsz=imgsz, conf=conf, iou=iou, verbose=False)[0]
    out = []
    for xyxy, cls, sc in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist(),
                             r.boxes.conf.tolist()):
        out.append({"cls": int(cls), "score": round(float(sc), 4),
                    "box": [round(float(v), 2) for v in xyxy]})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--test", required=True, help="测试图目录")
    ap.add_argument("--out-dir", default=None, help="ONNX 输出目录，默认与权重同目录")
    ap.add_argument("--export-imgsz", default="640,512,416,320")
    ap.add_argument("--ref", default="refs.json")
    ap.add_argument("--mosaic-dir", default=None, help="拼图输出目录；不给就不做拼图实验")
    ap.add_argument("--mosaic-groups", type=int, default=10, help="拼几张（每张 4 个图）")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.25, help="基准阈值；板端也是从 0.25 起调")
    ap.add_argument("--iou", type=float, default=0.45)
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()

    from ultralytics import YOLO

    weights = Path(args.weights).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else weights.parent
    model = YOLO(str(weights))

    imgs = list_imgs(Path(args.test).expanduser())
    if not imgs:
        raise SystemExit(f"!! {args.test} 下没有图片")
    log(f"测试图 {len(imgs)} 张")

    # 1) 多分辨率 ONNX（ultralytics 固定输出名，每导一次就要立刻改名）
    if not args.no_export:
        for s in [int(x) for x in args.export_imgsz.split(",") if x.strip()]:
            p = Path(model.export(format="onnx", imgsz=s, opset=12, simplify=False))
            dst = out_dir / f"{weights.stem}_{s}.onnx"
            shutil.move(str(p), str(dst))
            log(f"导出 {dst.name}  {dst.stat().st_size/1024/1024:.1f} MB")

    # 2) 基准：官方 predict 逐图结果
    refs: dict[str, list[dict]] = {}
    for p in imgs:
        refs[p.name] = boxes_of(model, p, args.imgsz, args.conf, args.iou)
    total = sum(len(v) for v in refs.values())
    log(f"基准：{len(refs)} 张图共 {total} 个框（conf>={args.conf}, imgsz={args.imgsz}）")
    Path(args.ref).write_text(json.dumps(refs, ensure_ascii=False, indent=1), encoding="utf-8")

    # 3) 拼图：2×2 拼成一张大图，模拟广域航拍。目标像素不变，画面变大
    if args.mosaic_dir:
        import cv2
        import numpy as np

        md = Path(args.mosaic_dir).expanduser()
        md.mkdir(parents=True, exist_ok=True)
        meta = []
        groups = [imgs[i:i + 4] for i in range(0, len(imgs), 4)][:args.mosaic_groups]
        for gi, group in enumerate(groups):
            if len(group) < 4:
                break
            tiles = [cv2.imread(str(p)) for p in group]
            if any(t is None for t in tiles):
                continue
            ch = max(t.shape[0] for t in tiles)
            cw = max(t.shape[1] for t in tiles)
            canvas = np.zeros((ch * 2, cw * 2, 3), np.uint8)
            comps = []
            for i, (t, p) in enumerate(zip(tiles, group)):
                y, x = (i // 2) * ch, (i % 2) * cw
                canvas[y:y + t.shape[0], x:x + t.shape[1]] = t
                comps.append({"name": p.name, "dx": x, "dy": y})
            out = md / f"mosaic_{gi:02d}.jpg"
            cv2.imwrite(str(out), canvas, [cv2.IMWRITE_JPEG_QUALITY, 95])
            meta.append({"path": str(out), "size": [canvas.shape[1], canvas.shape[0]],
                         "components": comps})
            log(f"拼图 {out.name}  {canvas.shape[1]}×{canvas.shape[0]}，含 {len(comps)} 张")

        mosaic_ref: dict[str, list[dict]] = {}
        for m in meta:
            acc = []
            for c in m["components"]:
                for b in refs.get(c["name"], []):
                    x1, y1, x2, y2 = b["box"]
                    acc.append({"cls": b["cls"], "score": b["score"],
                                "box": [x1 + c["dx"], y1 + c["dy"],
                                        x2 + c["dx"], y2 + c["dy"]]})
            mosaic_ref[Path(m["path"]).name] = acc
        (md / "mosaic_meta.json").write_text(
            json.dumps({"mosaics": meta, "refs": mosaic_ref}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        log(f"拼图基准：{sum(len(v) for v in mosaic_ref.values())} 个框（各图原始尺度结果按偏移拼起来）")

    log("完成")


if __name__ == "__main__":
    main()
