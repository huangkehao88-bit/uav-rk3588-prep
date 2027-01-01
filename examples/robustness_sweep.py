"""相机退化档位 × 检测精度的扫描。

要回答的问题不是"最高精度多少"，而是"退化到什么程度开始崩"。
这两件事对端侧部署的意义完全不同：前者是排名，后者是能不能用。

做法：把 VisDrone val 集按档位批量退化，重建 yolo 数据集，各自跑一遍 val，
比较 mAP 随档位怎么掉。

复用 camera_effects.py 的纯函数，保证和 ROS2 节点里跑的是同一份实现——
不然离线测出来的曲线和实际节点行为对不上。

用法：
  python examples/robustness_sweep.py --weights runs/full_b12_100e/weights/best.pt
  python examples/robustness_sweep.py --weights ... --levels ideal mild medium severe
  python examples/robustness_sweep.py --weights ... --limit 100      # 先小规模试跑
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import cv2

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "ros2_ws" / "src" / "uav_sim" / "scripts"))

from camera_effects import apply_all  # noqa: E402


# 四档的参数值和 docs/sim-weather.md 里的描述保持一致。
# 真实成像链的施加顺序在 apply_all 内部保证：模糊 -> 卷帘 -> 畸变 -> 噪声。
LEVELS = {
    "ideal": dict(blur_len=0, blur_angle=0, rolling=0.0, k1=0.0, k2=0.0, noise=0.0),
    "mild": dict(blur_len=3, blur_angle=0, rolling=0.01, k1=-0.04, k2=0.0, noise=1.0),
    "medium": dict(blur_len=5, blur_angle=0, rolling=0.02, k1=-0.10, k2=0.0, noise=1.5),
    "severe": dict(blur_len=9, blur_angle=0, rolling=0.04, k1=-0.18, k2=0.0, noise=3.0),
}

CLASS_NAMES = ["person", "bicycle", "car", "motorcycle", "bus", "truck"]


def build_degraded_set(img_dir, lbl_dir, out_root, params, limit=None):
    """把一个图像目录按参数整体退化，图片和标签分别落到 out_root/images、out_root/labels。

    返回 (写出的图片数, 拿到的标签数)。
    """
    imgs = sorted(list(img_dir.glob("*.jpg")) + list(img_dir.glob("*.png")))
    if limit:
        imgs = imgs[:limit]

    oi = out_root / "images"
    ol = out_root / "labels"
    oi.mkdir(parents=True, exist_ok=True)
    ol.mkdir(parents=True, exist_ok=True)

    cache = {}          # 畸变重映射表，同一档位内复用，否则每张图重算太慢
    n_img = n_lbl = 0
    for p in imgs:
        img = cv2.imread(str(p))
        if img is None:
            continue
        deg = apply_all(img, cache=cache, **params)
        cv2.imwrite(str(oi / p.name), deg)
        n_img += 1
        lf = lbl_dir / (p.stem + ".txt")
        if lf.exists():
            shutil.copy2(lf, ol / lf.name)
            n_lbl += 1
    return n_img, n_lbl


def write_data_yaml(root, nc):
    yml = root / "data.yaml"
    lines = [
        f"path: {root.as_posix()}",
        "train: images",
        "val: images",
        f"nc: {nc}",
        "names:",
    ]
    for i, name in enumerate(CLASS_NAMES[:nc]):
        lines.append(f"  {i}: {name}")
    yml.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return yml


def main():
    ap = argparse.ArgumentParser(description="相机退化档位 × 检测精度扫描")
    ap.add_argument("--weights", required=True, help="训练产出的 best.pt")
    ap.add_argument("--img-dir", default=r"D:\datasets\visdrone_yolo\images\val")
    ap.add_argument("--lbl-dir", default=r"D:\datasets\visdrone_yolo\labels\val")
    ap.add_argument("--out-root", default=str(REPO / "runs" / "robustness"))
    ap.add_argument("--levels", nargs="+", default=list(LEVELS.keys()),
                    choices=list(LEVELS.keys()))
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=None,
                    help="只取前 N 张，用来先小规模验证流程")
    ap.add_argument("--nc", type=int, default=6)
    ap.add_argument("--keep-sets", action="store_true",
                    help="保留退化后的图片（默认每档跑完就删，省磁盘）")
    args = ap.parse_args()

    w = Path(args.weights)
    if not w.exists():
        sys.exit(f"找不到权重：{w}")
    img_dir = Path(args.img_dir)
    lbl_dir = Path(args.lbl_dir)
    if not img_dir.exists():
        sys.exit(f"找不到图片目录：{img_dir}")

    from ultralytics import YOLO

    print("=" * 60)
    print(" 相机退化 × 检测精度")
    print(f" 权重 {w}")
    print(f" 图片 {img_dir}（{len(list(img_dir.glob('*.jpg')))} 张）")
    print(f" 档位 {args.levels}")
    print("=" * 60)

    model = YOLO(str(w))
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    rows = []
    for lv in args.levels:
        print(f"\n---- {lv} ----")
        t0 = time.time()

        set_root = out_root / lv
        if set_root.exists():
            shutil.rmtree(set_root)
        n_img, n_lbl = build_degraded_set(
            img_dir, lbl_dir, set_root, LEVELS[lv], limit=args.limit
        )
        print(f"  退化完成 {n_img} 张图 / {n_lbl} 个标签，用时 {time.time()-t0:.1f}s")

        yml = write_data_yaml(set_root, args.nc)
        t1 = time.time()
        r = model.val(data=str(yml), split="val", imgsz=args.imgsz,
                      batch=args.batch, verbose=False, plots=False)
        dt = time.time() - t1

        row = {
            "level": lv,
            "images": n_img,
            "params": LEVELS[lv],
            "map50": float(r.box.map50),
            "map50_95": float(r.box.map),
            "precision": float(r.box.mp),
            "recall": float(r.box.mr),
            "val_seconds": round(dt, 1),
        }
        rows.append(row)
        print(f"  mAP50 {row['map50']:.4f}   mAP50-95 {row['map50_95']:.4f}   "
              f"P {row['precision']:.4f}   R {row['recall']:.4f}   ({dt:.0f}s)")

        if not args.keep_sets:
            shutil.rmtree(set_root, ignore_errors=True)

    out_json = out_root / "results.json"
    out_json.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 60)
    print(f"{'档位':<10}{'mAP50':>10}{'mAP50-95':>12}{'Recall':>10}{'相对基线':>12}")
    print("-" * 60)
    base = rows[0]["map50"] if rows else 0.0
    for r in rows:
        drop = f"{100*(r['map50']-base)/base:+.1f}%" if base > 0 else "-"
        print(f"{r['level']:<10}{r['map50']:>10.4f}{r['map50_95']:>12.4f}"
              f"{r['recall']:>10.4f}{drop:>12}")
    print("=" * 60)
    print(f"已存 {out_json}")

    # 出曲线图，横轴用参数强度而不是档位名，因为档位名不是等距的
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        xs = [LEVELS[r["level"]]["blur_len"] for r in rows]
        fig, ax1 = plt.subplots(figsize=(7, 4.2), dpi=130)
        ax1.plot(xs, [100 * r["map50"] for r in rows], "o-", color="#2b7cd3",
                 label="mAP50")
        ax1.plot(xs, [100 * r["map50_95"] for r in rows], "s--", color="#d35400",
                 label="mAP50-95")
        ax1.set_xlabel("motion blur kernel length (px)")
        ax1.set_ylabel("accuracy (%)")
        ax1.grid(alpha=0.3)
        ax1.legend(loc="upper right")
        for x, r in zip(xs, rows):
            ax1.annotate(f"{100*r['map50']:.1f}", (x, 100 * r["map50"]),
                         textcoords="offset points", xytext=(0, 8),
                         ha="center", fontsize=8)
        ax1.set_title("Detection accuracy vs camera degradation")
        fig.tight_layout()
        png = REPO / "docs" / "assets" / "robustness_curve.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(png)
        print(f"曲线图 {png}")
    except ImportError:
        print("(没装 matplotlib，跳过画图)")


if __name__ == "__main__":
    main()
