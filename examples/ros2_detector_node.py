#!/usr/bin/env python3
"""ROS2 检测节点：订阅图像 → 推理 → 发布 bbox + 打延迟。

推理逻辑全在 `detector_core.py`（不依赖 ROS，可脱开 ROS 单独测），
本文件只是 ROS 壳：订阅/发布/计时。

后端可切换：`-p backend:=onnx`（VM 里用 onnxruntime）或 `-p backend:=rknn`
（板子上 rknn-toolkit-lite2）。板子到了只改这一个参数。

用法（先 source /opt/ros/humble/setup.bash）：
    python3 ros2_detector_node.py --ros-args \
        -p backend:=onnx -p model_path:=$HOME/Projects/smoke_rknn/yolo11n.onnx \
        -p annotate_topic:=/detections/image
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detector_core import OnnxBackend, RknnBackend  # noqa: E402


class DetectorNode(Node):
    def __init__(self) -> None:
        super().__init__("detector_node")
        self.declare_parameter("backend", "onnx")
        self.declare_parameter("model_path", "")
        self.declare_parameter("imgsz", 640)
        self.declare_parameter("image_topic", "/camera/image_raw")
        self.declare_parameter("annotate_topic", "")

        backend = self.get_parameter("backend").value
        model_path = self.get_parameter("model_path").value
        imgsz = int(self.get_parameter("imgsz").value)
        if not model_path:
            raise RuntimeError("必须给 model_path 参数")

        self.get_logger().info(f"backend={backend} model={model_path} imgsz={imgsz}")
        self.impl = (RknnBackend if backend == "rknn" else OnnxBackend)(model_path, imgsz)

        topic = self.get_parameter("image_topic").value
        self.sub = self.create_subscription(Image, topic, self.on_image, qos_profile_sensor_data)
        self.pub = self.create_publisher(Detection2DArray, "/detections", 10)
        self.get_logger().info(f"订阅 {topic}，发布 /detections")

        # 可选：把画好框的图发出去，方便 rviz2 / rqt_image_view 肉眼验收
        self.annotate_topic = self.get_parameter("annotate_topic").value
        self.img_pub = None
        if self.annotate_topic:
            self.img_pub = self.create_publisher(Image, self.annotate_topic, 10)
            self.get_logger().info(f"标注图发布到 {self.annotate_topic}")

        self.frames = 0
        self.acc_ms = 0.0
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
            hyp.hypothesis.score = b.score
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
        self.get_logger().info(
            f"{self.frames} 帧 | 平均 {avg:.1f} ms ({1000 / avg:.1f} FPS，仅推理段)")
        self.frames, self.acc_ms = 0, 0.0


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
