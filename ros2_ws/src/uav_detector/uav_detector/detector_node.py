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

import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

from .core import OnnxBackend, RknnBackend, TiledBackend, TiledVerifyBackend


class DetectorNode(Node):
    def __init__(self) -> None:
        super().__init__("detector_node")
        for name, default in (("backend", "onnx"), ("model_path", ""), ("imgsz", 640),
                              ("conf", 0.25), ("iou", 0.45),
                              ("image_topic", "/camera/image_raw"),
                              ("annotate_topic", "/detections/image"),
                              ("tile", 0), ("tile_overlap", 0.2),
                              ("tile_mode", "grid"), ("min_cover", 0.5)):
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
        self.create_timer(5.0, self.report)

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
        if stamp_ns > 0:
            lat = (self.get_clock().now().nanoseconds - stamp_ns) / 1e6
            # 开 use_sim_time 时，/clock 还没来时 now() 是 0，会算出负几千秒的假延迟
            if 0 <= lat < 60_000:
                self.acc_lat += lat
                self.n_lat += 1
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
