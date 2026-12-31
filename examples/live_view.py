#!/usr/bin/env python3
"""实时监视窗口：订阅 /detections/image（节点画好框的图）+ /detections（框数），
在画面上叠加帧率和框数，用 OpenCV 窗口显示。

用途：虚拟机里没有真机摄像头、也不想起 rviz2 时，用它一眼看链路是否在跑。
    python3 live_view.py            # 需要 DISPLAY，ssh 里跑要 export DISPLAY=:0
"""
from __future__ import annotations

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
    def __init__(self) -> None:
        super().__init__("live_view")
        self.create_subscription(Image, "/detections/image", self.on_img, qos_profile_sensor_data)
        self.create_subscription(Detection2DArray, "/detections", self.on_det, 10)
        self.n = 0
        self.t0 = time.time()
        self.fps = 0.0
        self.dets = 0
        self.total = 0
        self.create_timer(5.0, self.report)
        cv2.namedWindow(WIN, cv2.WINDOW_NORMAL)

    def on_det(self, msg: Detection2DArray) -> None:
        self.dets = len(msg.detections)
        self.total += self.dets

    def on_img(self, msg: Image) -> None:
        buf = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)
        img = buf[:, :, ::-1] if msg.encoding == "rgb8" else buf
        self.n += 1
        dt = time.time() - self.t0
        if dt >= 1.0:
            self.fps, self.n, self.t0 = self.n / dt, 0, time.time()

        vis = img.copy()
        cv2.rectangle(vis, (0, 0), (vis.shape[1], 36), (28, 28, 28), -1)
        cv2.putText(vis, f"{self.fps:5.1f} FPS   boxes {self.dets:2d}   /detections/image",
                    (8, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (0, 255, 0), 1, cv2.LINE_AA)
        cv2.imshow(WIN, vis)
        cv2.waitKey(1)

    def report(self) -> None:
        self.get_logger().info(f"{self.fps:.1f} FPS | 当前帧 {self.dets} 框 | 累计 {self.total} 框")


def main() -> None:
    rclpy.init()
    node = LiveView()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        cv2.destroyAllWindows()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
