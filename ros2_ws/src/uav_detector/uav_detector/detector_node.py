#!/usr/bin/env python3
"""ROS2 检测节点：订阅图像 → 推理 → 发布 `/detections`（+ 可选标注图）。

推理逻辑全在 `core.py`（不依赖 ROS）；本文件只是壳：参数、订阅、发布、计时。

后端与切片都靠参数切换，同一份代码在虚拟机和板子上跑：
    backend:=onnx   虚拟机，onnxruntime CPU
    backend:=rknn   板上，rknn-toolkit-lite2 + INT8 模型 + 三核 NPU
    tile:=2         开 2×2 切片（召回 +27 个点、耗时 ×4，见 docs/results.md）

用法：
    ros2 launch uav_detector detect.launch.py model_path:=/path/yolo11n_int8.rknn backend:=rknn
    ros2 run uav_detector detector_node --ros-args -p model_path:=... -p tile:=2
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

from .core import OnnxBackend, RknnBackend, TiledBackend, TiledVerifyBackend
from .coco_names import COCO_NAMES, name_of


class DetectorNode(Node):
    def __init__(self) -> None:
        super().__init__("detector_node")
        for name, default in (("backend", "onnx"), ("model_path", ""), ("imgsz", 640),
                              ("conf", 0.25), ("iou", 0.45),
                              ("image_topic", "/camera/image_raw"),
                              ("annotate_topic", "/detections/image"),
                              ("tile", 0), ("tile_overlap", 0.2),
                              ("tile_mode", "grid"), ("min_cover", 0.5),
                              ("jsonl_path", ""), ("record_bag", False),
                              ("bag_dir", ""), ("bag_topics", "")):
            self.declare_parameter(name, default)

        g = lambda n: self.get_parameter(n).value          # noqa: E731
        backend, model_path = g("backend"), g("model_path")
        imgsz, conf, iou = int(g("imgsz")), float(g("conf")), float(g("iou"))
        tile, overlap = int(g("tile")), float(g("tile_overlap"))
        tile_mode, min_cover = g("tile_mode"), float(g("min_cover"))
        if not model_path:
            raise RuntimeError("必须给 model_path（ONNX 或 RKNN 文件路径）")

        cls = RknnBackend if backend == "rknn" else OnnxBackend
        self.impl = cls(model_path, imgsz, conf, iou)
        if tile > 1 and tile_mode == "verify":
            shape = f"{tile}×{tile} 按需补跑（覆盖阈值 {min_cover}）"
        elif tile > 1:
            shape = f"{tile}×{tile} 全切片（重叠 {overlap}）"
        else:
            shape = "整图"
        self.get_logger().info(
            f"backend={backend} model={model_path} imgsz={imgsz} conf={conf} iou={iou} | {shape}")

        if tile > 1:
            if tile_mode == "verify":
                self.impl = TiledVerifyBackend(self.impl, tile, tile, overlap, conf, iou, min_cover)
            else:
                self.impl = TiledBackend(self.impl, tile, tile, overlap, conf, iou)

        topic = g("image_topic")
        self.sub = self.create_subscription(Image, topic, self.on_image, qos_profile_sensor_data)
        self.pub = self.create_publisher(Detection2DArray, "/detections", 10)
        self.get_logger().info(f"订阅 {topic} → 发布 /detections")

        self.annotate_topic = g("annotate_topic")
        self.img_pub = (self.create_publisher(Image, self.annotate_topic, 10)
                        if self.annotate_topic else None)

        self.frames, self.acc_ms, self.n_box = 0, 0.0, 0
        self.acc_lat, self.n_lat = 0.0, 0
        self.acc_tiles, self.n_tiles = 0, 0
        self.frames_total = 0
        self.create_timer(5.0, self.report)

        # 结构化日志：上板之后画面只有眼睛能看，出问题要使日志回放，靠的就是这个 jsonl
        self.jsonl_path = g("jsonl_path")
        self.jsonl_f = None
        if self.jsonl_path:
            self._open_jsonl(backend, model_path, imgsz, conf, iou, tile, tile_mode)

        # 录包开关：录的是输入图像 + 检测结果，事后能原样重放同一段数据
        self.bag_proc = None
        if bool(g("record_bag")):
            self._start_bag(g("bag_dir"), g("bag_topics"), topic)

    def _open_jsonl(self, backend: str, model_path: str, imgsz: int,
                    conf: float, iou: float, tile: int, tile_mode: str) -> None:
        """打开 jsonl 并写第一行 meta（模型、参数、类别表），后面每帧一行。"""
        d = os.path.dirname(os.path.abspath(self.jsonl_path))
        if d:
            os.makedirs(d, exist_ok=True)
        self.jsonl_f = open(self.jsonl_path, "w", encoding="utf-8")
        meta = {
            "type": "meta",
            "t_wall": time.time(),
            "backend": backend,
            "model": os.path.basename(model_path),
            "model_path": model_path,
            "imgsz": imgsz,
            "conf": conf,
            "iou": iou,
            "tile": tile,
            "tile_mode": tile_mode,
            "classes": COCO_NAMES,
        }
        self.jsonl_f.write(json.dumps(meta, ensure_ascii=False) + "\n")
        self.jsonl_f.flush()
        self.get_logger().info(f"逐帧日志 → {self.jsonl_path}")

    def _start_bag(self, bag_dir: str, bag_topics: str, image_topic: str) -> None:
        """拉起 `ros2 bag record` 子进程，节点退出时把它正常收尾。"""
        import datetime

        if bag_dir:
            out = bag_dir
        else:
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            out = os.path.join("bags", f"run-{stamp}")
        d = os.path.dirname(os.path.abspath(out))
        if d:
            os.makedirs(d, exist_ok=True)
        topics = [t for t in bag_topics.split(",") if t.strip()] or [image_topic, "/detections"]
        cmd = ["ros2", "bag", "record", "-o", out, *topics]
        self.get_logger().info("开始录包：" + " ".join(cmd))
        try:
            self.bag_proc = subprocess.Popen(          # noqa: S603
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                preexec_fn=os.setsid)
        except Exception as exc:                        # noqa: BLE001
            self.get_logger().error(f"录包启动失败：{exc}")
            self.bag_proc = None

    def on_image(self, msg: Image) -> None:
        import cv2

        h, w = msg.height, msg.width
        buf = np.frombuffer(msg.data, dtype=np.uint8)
        if msg.encoding in ("bgr8", "rgb8"):
            img = buf.reshape(h, w, 3)
            if msg.encoding == "rgb8":
                img = img[:, :, ::-1]
        elif msg.encoding in ("mono8", "8UC1"):
            img = cv2.cvtColor(buf.reshape(h, w), cv2.COLOR_GRAY2BGR)
        else:
            self.get_logger().warning(f"不支持的编码 {msg.encoding}，跳过")
            return

        t0 = time.perf_counter()
        boxes = self.impl.infer(np.ascontiguousarray(img))
        dt_ms = (time.perf_counter() - t0) * 1000
        self.frames += 1
        self.acc_ms += dt_ms
        self.n_box += len(boxes)

        # 端到端延迟：消息发出（或 bag 录制）时的 stamp → 现在。bag 回放时这个数才有意义，
        # 实时相机下它也含相机曝光+传输，所以只报均值不吹单帧。
        stamp_ns = msg.header.stamp.sec * 10**9 + msg.header.stamp.nanosec
        lat = None
        if stamp_ns > 0:
            lat = (self.get_clock().now().nanoseconds - stamp_ns) / 1e6
            # 开 use_sim_time 时，/clock 还没来时 now() 是 0，会算出负几千秒的假延迟
            if 0 <= lat < 60_000:
                self.acc_lat += lat
                self.n_lat += 1
            else:
                lat = None
        if hasattr(self.impl, "tiles_last"):
            self.acc_tiles += self.impl.tiles_last
            self.n_tiles += 1

        out = Detection2DArray()
        out.header = msg.header
        for b in boxes:
            d = Detection2D()
            d.bbox.center.position.x = (b.x1 + b.x2) / 2
            d.bbox.center.position.y = (b.y1 + b.y2) / 2
            d.bbox.size_x = b.x2 - b.x1
            d.bbox.size_y = b.y2 - b.y1
            hyp = ObjectHypothesisWithPose()
            hyp.hypothesis.class_id = str(b.cls)
            hyp.hypothesis.score = float(b.score)
            d.results.append(hyp)
            out.detections.append(d)
        self.pub.publish(out)

        if self.img_pub is not None:
            vis = img.copy()
            for b in boxes:
                cv2.rectangle(vis, (int(b.x1), int(b.y1)), (int(b.x2), int(b.y2)), (0, 255, 0), 2)
                cv2.putText(vis, f"{b.cls}:{b.score:.2f}", (int(b.x1), max(int(b.y1) - 5, 12)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
            m = Image()
            m.header = msg.header
            m.height, m.width, m.encoding = vis.shape[0], vis.shape[1], "bgr8"
            m.step = vis.shape[1] * 3
            m.data = vis.tobytes()
            self.img_pub.publish(m)

        self.frames_total += 1
        if self.jsonl_f is not None:
            self._log_frame(msg, boxes, dt_ms, lat, stamp_ns)

    def _log_frame(self, msg, boxes, dt_ms: float, lat, stamp_ns: int) -> None:
        """一帧一行：时间戳 + 耗时 + 每个框的类、分数、四角坐标。"""
        rec = {
            "type": "frame",
            "frame": self.frames_total,
            "t_wall": round(time.time(), 3),
            "stamp_ns": int(stamp_ns),
            "infer_ms": round(dt_ms, 2),
            "latency_ms": round(lat, 1) if lat is not None else None,
            "width": int(msg.width),
            "height": int(msg.height),
            "n": len(boxes),
            "boxes": [
                {
                    "c": int(b.cls),
                    "name": name_of(b.cls),
                    "s": round(float(b.score), 4),
                    "x1": round(float(b.x1), 1),
                    "y1": round(float(b.y1), 1),
                    "x2": round(float(b.x2), 1),
                    "y2": round(float(b.y2), 1),
                }
                for b in boxes
            ],
        }
        self.jsonl_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if self.frames_total % 20 == 0:
            self.jsonl_f.flush()

    def report(self) -> None:
        if not self.frames:
            return
        avg = self.acc_ms / self.frames
        msg = (f"{self.frames} 帧 | 平均 {avg:.1f} ms ({1000/avg:.1f} FPS，仅推理段)"
               f" | 平均 {self.n_box/self.frames:.1f} 框/帧")
        if self.n_lat:
            msg += f" | 端到端 {self.acc_lat/self.n_lat:.0f} ms（stamp→出框）"
        if self.n_tiles:
            msg += (f" | 补跑 {self.acc_tiles/self.n_tiles:.1f}/{self.impl.planned_last} 格"
                    f"（{self.acc_tiles/self.n_tiles/max(self.impl.planned_last,1)*100:.0f}%）")
        self.get_logger().info(msg)
        self.frames, self.acc_ms, self.n_box = 0, 0.0, 0
        self.acc_lat, self.n_lat = 0.0, 0
        self.acc_tiles, self.n_tiles = 0, 0

    def destroy_node(self) -> bool:
        """收尾：jsonl flush + 关闭，bag 子进程发 SIGINT 让它写出 metadata.yaml。"""
        if self.jsonl_f is not None:
            try:
                self.jsonl_f.flush()
                self.jsonl_f.close()
                self.get_logger().info(f"逐帧日志收尾：{self.jsonl_path}（共 {self.frames_total} 帧）")
            except Exception as exc:                    # noqa: BLE001
                self.get_logger().warning(f"逐帧日志收尾异常：{exc}")
            self.jsonl_f = None
        if self.bag_proc is not None:
            try:
                os.killpg(os.getpgid(self.bag_proc.pid), signal.SIGINT)
                self.bag_proc.wait(timeout=15)
                self.get_logger().info("录包收尾完成")
            except Exception as exc:                    # noqa: BLE001
                self.get_logger().warning(f"录包收尾异常：{exc}")
                try:
                    self.bag_proc.kill()
                except Exception:                       # noqa: BLE001
                    pass
            self.bag_proc = None
        return super().destroy_node()


def main() -> None:
    rclpy.init()
    node = DetectorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
