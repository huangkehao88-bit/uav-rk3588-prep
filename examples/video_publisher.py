#!/usr/bin/env python3
"""图像源节点：把一段视频或一批图片按固定频率发到 /camera/image_raw。

板子没到、也没有真机摄像头时，用它顶替相机，让检测节点能跑完整链路。
真机上换成 usb_cam / v4l2_camera 即可，话题名一致就不用改检测节点。

用法：
    python3 video_publisher.py --source ~/datasets --rate 10
    python3 video_publisher.py --source ~/Videos/drone.mp4 --rate 30
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class ImageSource(Node):
    def __init__(self, source: str, rate: float, topic: str, loop: bool) -> None:
        super().__init__("image_source")
        # 必须和检测端一样用 sensor_data（best effort）：一帧 BGR 上兆字节，
        # 走 reliable 会分片重传，实测把 10 Hz 拖到 2~3 Hz。
        self.pub = self.create_publisher(Image, topic, qos_profile_sensor_data)
        self.rate = rate
        self.loop = loop
        self.frames: list = []
        self.cache: dict = {}
        self.video = None

        p = Path(source).expanduser()
        if p.is_dir():
            self.frames = sorted(x for x in p.rglob("*") if x.suffix.lower() in IMG_EXT)
            if not self.frames:
                raise RuntimeError(f"{p} 下没有图片")
            self.mode = "images"
            self.get_logger().info(f"{len(self.frames)} 张图片，按 {rate} Hz 循环发到 {topic}")
        else:
            import cv2

            self.cap = cv2.VideoCapture(str(p))
            if not self.cap.isOpened():
                raise RuntimeError(f"打不开视频 {p}")
            self.mode = "video"
            self.get_logger().info(f"视频 {p}，按 {rate} Hz 发到 {topic}")

        self.i = 0
        self.sent = 0
        self.create_timer(1.0 / rate, self.tick)

    def tick(self) -> None:
        import cv2

        if self.mode == "images":
            if self.i >= len(self.frames):
                if not self.loop:
                    self.get_logger().info(f"发完 {self.sent} 帧")
                    raise SystemExit
                self.i = 0
            bgr = self.cache.get(self.i)          # 解码只做一次，循环播放不再吃 IO
            if bgr is None:
                bgr = cv2.imread(str(self.frames[self.i]))
                self.cache[self.i] = bgr
            self.i += 1
        else:
            ok, bgr = self.cap.read()
            if not ok:
                if not self.loop:
                    self.get_logger().info(f"视频结束，共 {self.sent} 帧")
                    raise SystemExit
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, bgr = self.cap.read()
                if not ok:
                    return

        if bgr is None:
            return
        m = Image()
        m.header.stamp = self.get_clock().now().to_msg()
        m.header.frame_id = "camera"
        m.height, m.width, m.encoding = bgr.shape[0], bgr.shape[1], "bgr8"
        m.step = bgr.shape[1] * 3
        m.data = bgr.tobytes()
        self.pub.publish(m)
        self.sent += 1

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--topic", default="/camera/image_raw")
    ap.add_argument("--no-loop", action="store_true")
    args, _ = ap.parse_known_args()          # 容忍 --ros-args

    rclpy.init()
    node = ImageSource(args.source, args.rate, args.topic, not args.no_loop)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
