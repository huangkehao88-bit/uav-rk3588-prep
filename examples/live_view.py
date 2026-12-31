#!/usr/bin/env python3
"""实时监视窗口：拿到原始图像 + 检测框，自己画框叠加帧率，用 OpenCV 窗口显示。

为什么默认订阅原始图像而不是节点画好的 `/detections/image`：
一帧 640×480 BGR 是 0.9 MB，走 DDS 要序列化/反序列化一遍。让节点发布带框大图，
等于每帧多一次 0.9 MB 的往返，实测把回放链路的输出帧率从 3+ FPS 压到 0.8 FPS——
板端更明显，NPU 省下的时间会被这次拷贝吃回去。所以默认由显示端合并，节点只发框。

    python3 live_view.py                     # 默认：/camera/image_raw + /detections
    python3 live_view.py --legacy            # 旧行为：直接看 /detections/image
"""
from __future__ import annotations

import argparse
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2DArray

WIN = "detector live view"


class LiveView(Node):
    def __init__(self, image_topic: str = "/camera/image_raw", legacy: bool = False) -> None:
        super().__init__("live_view")
        self.legacy = legacy
        self.image_topic = "/detections/image" if legacy else image_topic
        self.create_subscription(Image, self.image_topic, self.on_img, qos_profile_sensor_data)
        self.create_subscription(Detection2DArray, "/detections", self.on_det, 10)
        self.boxes: list = []          # [(x1,y1,x2,y2,score,cls)] 最近一帧的框
        self.n = 0
        self.t0 = time.time()
        self.fps = 0.0
        self.dets = 0
        self.total = 0
        self.create_timer(5.0, self.report)
        # 注意：这里刻意不调 resizeWindow/moveWindow。在 X11 上对还没 map 的窗口调用
        # 会触发 X 错误，进程直接无输出退出（踩过一次，排查了半小时）。
        # 窗口位置交给外部的 wmctrl 摆。
        cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)

    def on_det(self, msg: Detection2DArray) -> None:
        self.dets = len(msg.detections)
        self.total += self.dets
        self.boxes = []
        for d in msg.detections:
            cx, cy = d.bbox.center.position.x, d.bbox.center.position.y
            w, h = d.bbox.size_x, d.bbox.size_y
            score = d.results[0].hypothesis.score if d.results else 0.0
            cls = d.results[0].hypothesis.class_id if d.results else "?"
            self.boxes.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, score, cls))

    def on_img(self, msg: Image) -> None:
        buf = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)
        img = np.ascontiguousarray(buf[:, :, ::-1] if msg.encoding == "rgb8" else buf)
        self.n += 1
        dt = time.time() - self.t0
        if dt >= 1.0:
            self.fps, self.n, self.t0 = self.n / dt, 0, time.time()

        vis = img if self.legacy else img.copy()
        if not self.legacy:                       # 自己画框（节点那边就没必要发大图）
            for x1, y1, x2, y2, score, cls in self.boxes:
                cv2.rectangle(vis, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
                cv2.putText(vis, f"{cls}:{score:.2f}", (int(x1), max(int(y1) - 5, 12)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2)
        cv2.rectangle(vis, (0, 0), (vis.shape[1], 34), (28, 28, 28), -1)
        cv2.putText(vis, f"{self.fps:5.1f} FPS   boxes {len(self.boxes) if not self.legacy else self.dets:2d}"
                         f"   {self.image_topic}",
                    (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1, cv2.LINE_AA)
        cv2.imshow(WIN, vis)
        cv2.waitKey(1)

    def report(self) -> None:
        self.get_logger().info(f"{self.fps:.1f} FPS | 当前帧 {self.dets} 框 | 累计 {self.total} 框")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image-topic", default="/camera/image_raw")
    ap.add_argument("--legacy", action="store_true", help="订阅 /detections/image（节点已画好框）")
    args, _ = ap.parse_known_args()

    rclpy.init()
    node = LiveView(args.image_topic, args.legacy)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        cv2.destroyAllWindows()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
