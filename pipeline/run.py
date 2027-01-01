#!/usr/bin/env python3
"""流水线主程序：采集 → 推理 → 跟踪 → 预测 → 画框 → 写视频，并统计每段耗时。

用法：
    # 图片目录（按文件名排序当序列；VisDrone 同一序列号的图是连续帧，可测跟踪）
    python -m pipeline.run --source D:/datasets/visdrone_yolo/images/val --limit 150 --out out.mp4

    # 视频文件
    python -m pipeline.run --source path/to/video.mp4

    # 只统计不写视频
    python -m pipeline.run --source ... --no-video

    # 单独看某一环的耗时（跳过跟踪和画框）
    python -m pipeline.run --source ... --no-video --no-track
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from .track import ByteTrack, predict_next
from .types import Box, Frame

NAMES = ["person", "bicycle", "car", "motorcycle", "bus", "truck"]
COLORS = [
    (60, 60, 255), (255, 220, 60), (60, 220, 60),
    (60, 200, 255), (255, 120, 60), (220, 80, 220),
]


# ---------------------------------------------------------------- 计时
class Stats:
    """按阶段收集耗时，输出 p50 / p95 / 均值。"""

    def __init__(self):
        self.data: dict[str, list[float]] = {}

    def add(self, name: str, ms: float) -> None:
        self.data.setdefault(name, []).append(ms)

    def report(self) -> str:
        lines = [f"{'stage':<14}{'mean':>9}{'p50':>9}{'p95':>9}{'max':>9}"]
        lines.append("-" * 50)
        for name, v in self.data.items():
            a = np.array(v, dtype=np.float64)
            lines.append(f"{name:<14}{a.mean():>9.2f}{np.percentile(a, 50):>9.2f}"
                         f"{np.percentile(a, 95):>9.2f}{a.max():>9.2f}")
        if "total" in self.data:
            a = np.array(self.data["total"])
            fps = 1000.0 / a.mean() if a.mean() > 0 else 0.0
            lines.append("-" * 50)
            lines.append(f"{'FPS (mean)':<14}{fps:>9.2f}")
        return "\n".join(lines)


# ---------------------------------------------------------------- 采集
class ImageDirCapture:
    """图片目录当序列。按文件名排序，可加前缀过滤出一段连续帧。

    VisDrone 文件名形如 `9999955_00000_d_0000005.jpg`，
    前缀 `9999955_00000` 就是一段连续视频，适合测跟踪。
    """

    def __init__(self, path: str, limit: int = 0, prefix: str = ""):
        p = Path(path)
        files = [*p.glob("*.jpg"), *p.glob("*.png")]
        if prefix:
            files = [f for f in files if f.stem.startswith(prefix)]
        self.files = sorted(files)
        if limit:
            self.files = self.files[:limit]
        if not self.files:
            raise SystemExit(f"没找到图片：{path}  prefix={prefix!r}")

    def __len__(self):
        return len(self.files)

    def __iter__(self):
        t0 = time.perf_counter()
        for i, f in enumerate(self.files):
            img = cv2.imread(str(f))
            if img is None:
                continue
            yield Frame(index=i, ts=(time.perf_counter() - t0), image=img,
                        meta={"name": f.stem})


class VideoCapture:
    """视频文件。按原始帧率给出时间戳。"""

    def __init__(self, path: str, limit: int = 0):
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise SystemExit(f"打不开视频：{path}")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.limit = limit

    def __len__(self):
        n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        return min(n, self.limit) if self.limit else n

    def __iter__(self):
        i = 0
        while True:
            ok, img = self.cap.read()
            if not ok:
                break
            yield Frame(index=i, ts=i / self.fps, image=img, meta={})
            i += 1
            if self.limit and i >= self.limit:
                break
        self.cap.release()


# ---------------------------------------------------------------- 推理
class UltralyticsInfer:
    """用 ultralytics 直接推理。简单可靠，作为「软件基线」。

    上板后换成 RknnInfer（rknnlite），接口一致：infer(bgr) -> list[Box]
    """

    def __init__(self, model: str, conf: float = 0.35, iou: float = 0.45,
                 imgsz: int = 640, device: int | str = 0):
        from ultralytics import YOLO
        self.model = YOLO(model)
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz
        self.device = device

    def infer(self, bgr: np.ndarray) -> list[Box]:
        r = self.model.predict(
            bgr, imgsz=self.imgsz, conf=self.conf, iou=self.iou,
            device=self.device, verbose=False, max_det=300,
        )[0]
        out: list[Box] = []
        if r.boxes is None or len(r.boxes) == 0:
            return out
        xyxy = r.boxes.xyxy.cpu().numpy()
        conf = r.boxes.conf.cpu().numpy()
        cls = r.boxes.cls.cpu().numpy().astype(int)
        for (x1, y1, x2, y2), c, k in zip(xyxy, conf, cls):
            out.append(Box(float(x1), float(y1), float(x2), float(y2), float(c), int(k)))
        return out


# ---------------------------------------------------------------- 画框
def draw(frame: np.ndarray, tracks, show_trail: bool = True, show_pred: bool = True):
    """把轨迹画到帧上。

    只给「命中 ≥ 3 次」的轨迹画尾迹和预测箭头：
    刚建轨迹还没确认的目标位置本身就不可信，给它们画长尾迹会把画面糊掉。
    """
    canvas = frame.copy()
    for t in tracks:
        stable = t.hits >= 3
        if t.time_since_update == 0:
            color = COLORS[t.cls % len(COLORS)]
            thick = 2 if stable else 1
        else:
            color = (120, 120, 120)      # 暂时丢失的轨迹画灰
            thick = 1

        b = t.box
        x1, y1, x2, y2 = int(b.x1), int(b.y1), int(b.x2), int(b.y2)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, thick)

        if stable:
            label = f"{t.track_id}:{NAMES[t.cls] if t.cls < len(NAMES) else t.cls}"
            cv2.putText(canvas, label, (x1, max(12, y1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)

        if show_trail and stable and len(t.history) > 1:
            pts = np.array(t.history[-12:], dtype=np.int32)
            cv2.polylines(canvas, [pts], False, color, 1, cv2.LINE_AA)

        if show_pred and stable and t.predicted is not None:
            px, py = int(t.predicted[0]), int(t.predicted[1])
            cv2.drawMarker(canvas, (px, py), color, cv2.MARKER_CROSS, 8, 1)
            cv2.arrowedLine(canvas, (int(b.cx), int(b.cy)), (px, py), color, 1, tipLength=0.35)
    return canvas


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="视频文件或图片目录")
    ap.add_argument("--prefix", default="", help="图片目录时按文件名前缀过滤出一段连续帧")
    ap.add_argument("--model", default="yolo11n.pt")
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--iou", type=float, default=0.45)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="0")
    ap.add_argument("--limit", type=int, default=0, help="最多处理多少帧")
    ap.add_argument("--out", default="", help="输出视频路径，空则不写")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--no-track", action="store_true")
    ap.add_argument("--high", type=float, default=0.5, help="ByteTrack 高分门限")
    ap.add_argument("--low", type=float, default=0.1, help="ByteTrack 低分门限")
    ap.add_argument("--min-hits", type=int, default=1)
    args = ap.parse_args()

    # ---- 采集源 ----
    src = Path(args.source)
    if src.is_dir():
        cap = ImageDirCapture(args.source, args.limit, args.prefix)
    else:
        cap = VideoCapture(args.source, args.limit)
    print(f"源：{args.source}   共 {len(cap)} 帧")

    infer = UltralyticsInfer(args.model, args.conf, args.iou, args.imgsz, args.device)
    tracker = ByteTrack(high_thresh=args.high, low_thresh=args.low,
                        min_hits=args.min_hits) if not args.no_track else None

    stats = Stats()
    writer = None
    n_frames = 0
    n_boxes = 0
    n_tracks = 0

    try:
        for fr in cap:
            t_frame = time.perf_counter()

            t = time.perf_counter()
            dets = infer.infer(fr.image)
            stats.add("infer", (time.perf_counter() - t) * 1000)

            if tracker is not None:
                t = time.perf_counter()
                tracks = tracker.update(dets)
                stats.add("track", (time.perf_counter() - t) * 1000)

                t = time.perf_counter()
                predict_next(tracks, horizon=1)
                stats.add("predict", (time.perf_counter() - t) * 1000)

                t = time.perf_counter()
                vis = draw(fr.image, tracks)
                stats.add("draw", (time.perf_counter() - t) * 1000)

                n_tracks += sum(1 for x in tracks if x.time_since_update == 0)
            else:
                tracks = []
                vis = draw(fr.image, [])
                n_tracks = 0

            n_boxes += len(dets)
            total_ms = (time.perf_counter() - t_frame) * 1000
            stats.add("total", total_ms)

            if not args.no_video and args.out:
                if writer is None:
                    h, w = vis.shape[:2]
                    writer = cv2.VideoWriter(args.out, cv2.VideoWriter_fourcc(*"mp4v"),
                                             25.0, (w, h))
                writer.write(vis)

            n_frames += 1
            if n_frames % 25 == 0:
                print(f"  {n_frames} 帧  {len(dets)} 框  {len(tracks)} 轨迹  {total_ms:.1f} ms")

    finally:
        if writer is not None:
            writer.release()

    print()
    print("=" * 50)
    print(f"帧数 {n_frames}   平均每帧 {n_boxes / max(1, n_frames):.1f} 框   "
          f"平均每帧 {n_tracks / max(1, n_frames):.1f} 活跃轨迹")
    print("=" * 50)
    print(stats.report())
    if args.out and not args.no_video:
        print(f"\n视频已写：{args.out}")


if __name__ == "__main__":
    main()
