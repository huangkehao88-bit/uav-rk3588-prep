#!/usr/bin/env python3
"""把「仿真里到底在飞什么」抓成图。

订阅 `/camera/image_raw` + `/detections`，每 `every_s` 秒存一张带检测框的画面，
最后拼成一张 2×2 关键帧图。存在的意义：ROS2 里所有节点都是无头进程，
不看图根本不知道跑的是对是错。

    ros2 run uav_sim snap_servo          # 或 python3 examples/snap_servo.py
    # 产出：$OUT/f_001.png … 以及 $OUT/keyframes.png

刻意不用 cv_bridge：Image 就是 bgr8 的裸字节，多一个依赖就多一个装不上的理由。
"""
from __future__ import annotations

import glob
import os

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2DArray

COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant "
        "stop_sign parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe "
        "backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite bat_glove "
        "skateboard surfboard racket bottle wine_glass cup fork knife spoon bowl banana apple "
        "sandwich orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed "
        "dining_table toilet tv laptop mouse remote keyboard cell_phone microwave oven toaster "
        "sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()


def to_bgr(msg: Image) -> np.ndarray | None:
    if msg.encoding not in ("bgr8", "rgb8"):
        return None
    buf = np.frombuffer(msg.data, dtype=np.uint8)
    img = buf.reshape(msg.height, msg.width, 3)
    return img[:, :, ::-1].copy() if msg.encoding == "rgb8" else img.copy()


class Snapper(Node):
    def __init__(self) -> None:
        super().__init__("snap_servo")
        for name, default in (("out_dir", "/tmp/servo_frames"), ("every_s", 2.0), ("max_n", 40)):
            self.declare_parameter(name, default)
        g = lambda n: self.get_parameter(n).value                     # noqa: E731
        self.out = str(g("out_dir"))
        os.makedirs(self.out, exist_ok=True)
        self.max_n = int(g("max_n"))
        self.img: np.ndarray | None = None
        self.dets: Detection2DArray | None = None
        self.n = 0
        # 相机用 sensor_data（BEST_EFFORT）发布，这里必须跟着降级，否则一条也收不到：
        # "offering incompatible QoS ... RELIABILITY" 是 image 话题最常见的坑
        self.create_subscription(Image, "/camera/image_raw", self.on_img, qos_profile_sensor_data)
        self.create_subscription(Detection2DArray, "/detections", self.on_det, 10)
        self.create_timer(float(g("every_s")), self.snap)
        self.get_logger().info(f"抓帧器就绪 → {self.out}（每 {float(g('every_s')):.1f} s 一张）")

    def on_img(self, msg: Image) -> None:
        self.img = to_bgr(msg)

    def on_det(self, msg: Detection2DArray) -> None:
        self.dets = msg

    def snap(self) -> None:
        if self.img is None or self.n >= self.max_n:
            return
        im = self.img.copy()
        h, w = im.shape[:2]
        n_box = 0
        if self.dets is not None:
            for d in self.dets.detections:
                if not d.results:
                    continue
                cx, cy = d.bbox.center.position.x, d.bbox.center.position.y
                bw, bh = d.bbox.size_x, d.bbox.size_y
                x1, y1 = int(cx - bw / 2), int(cy - bh / 2)
                x2, y2 = int(cx + bw / 2), int(cy + bh / 2)
                hyp = d.results[0].hypothesis
                try:
                    name = COCO[int(hyp.class_id)]
                except (ValueError, IndexError):
                    name = str(hyp.class_id)
                cv2.rectangle(im, (x1, y1), (x2, y2), (0, 255, 255), 2)
                cv2.putText(im, f"{name} {hyp.score:.2f}", (x1, max(14, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
                n_box += 1
        # 画面中心十字：视觉伺服就是要把目标拉到这里
        cv2.drawMarker(im, (w // 2, h // 2), (0, 255, 0), cv2.MARKER_CROSS, 26, 2)
        self.n += 1
        cv2.putText(im, f"frame {self.n:03d}  {n_box} boxes", (12, h - 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imwrite(f"{self.out}/f_{self.n:03d}.png", im)

    # ---- 收尾：均匀取 4 张拼成 2×2 -------------------------------------
    def make_keyframes(self) -> str | None:
        files = sorted(glob.glob(f"{self.out}/f_*.png"))
        if len(files) < 4:
            return None
        # 前 1/4 通常是起飞阶段：高度还不到 5 m，画面只有一片蓝色机身、一个框都没有。
        # 关键帧要从「已经在飞、而且有框」的阶段取，否则拼图看不出闭环在干什么。
        n = len(files)
        idx = [n // 4, n // 2, n * 3 // 4, n - 1]
        tiles = []
        for i in idx:
            im = cv2.imread(files[i])
            if im is None:
                continue
            im = cv2.resize(im, (480, 480))
            cv2.putText(im, f"#{i + 1}", (14, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            tiles.append(im)
        while len(tiles) < 4:                                       # 兜底：不足 4 张就复制最后一张
            tiles.append(tiles[-1].copy())
        out = f"{self.out}/keyframes.png"
        cv2.imwrite(out, np.vstack([np.hstack(tiles[:2]), np.hstack(tiles[2:])]))
        return out


def main() -> None:
    import sys
    if "--rebuild" in sys.argv:                                     # 只重拼，不重跑
        rclpy.init()
        node = Snapper()
        path = node.make_keyframes()
        node.destroy_node()
        rclpy.shutdown()
        print(f"关键帧拼图：{path}")
        return
    rclpy.init()
    node = Snapper()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        path = node.make_keyframes()
        if path:
            print(f"关键帧拼图：{path}")
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
