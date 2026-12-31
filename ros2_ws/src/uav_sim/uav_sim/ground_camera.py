#!/usr/bin/env python3
"""合成俯视相机：订阅位姿，按「地面纹理 + 垂直俯视」渲染出 640×640 画面。

    订阅  /uav/pose          geometry_msgs/PoseStamped
    发布  /camera/image_raw  sensor_msgs/Image (bgr8)
    发布  /camera/info       sensor_msgs/CameraInfo（内参按 FOV 反推，给未来接标定用）

几何关系：覆盖宽度 = 2·h·tan(FOV/2)，每像素米数 = 覆盖宽度 / 画面边长。
纹理铺成 `ground_w` 米宽的地面，世界原点落在纹理中心，
**画面第 0 行必须是最北**（写反会让目标南北颠倒，见 docs/sitl-setup.md 坑 3）。

障碍（`obstacles="n,e,r;n,e,r"`）画成深灰圆盘 + 浅灰描边 + 中心十字。
刻意不用红/黄这类饱和色：红色圆盘会被 YOLO 判成 stop_sign，
那样障碍就混进目标列表，视觉伺服会去"巡访"障碍物本身。
"""
from __future__ import annotations

import math

import cv2
import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image


class GroundCamera(Node):
    def __init__(self) -> None:
        super().__init__("ground_camera")
        for name, default in (("texture", ""), ("ground_w", 24.0), ("fov", 60.0),
                              ("size", 640), ("rate_hz", 15.0), ("pose_topic", "/uav/pose"),
                              ("image_topic", "/camera/image_raw"), ("obstacles", "")):
            self.declare_parameter(name, default)
        g = lambda n: self.get_parameter(n).value                     # noqa: E731
        path = str(g("texture"))
        if not path:
            raise RuntimeError("必须给 texture（地面纹理图路径）")

        self.tex = cv2.imread(path)
        if self.tex is None:
            raise RuntimeError(f"读不到纹理图：{path}")
        self.ground_w = float(g("ground_w"))
        self.fov = float(g("fov"))
        self.size = int(g("size"))
        self.res = self.ground_w / self.tex.shape[1]                  # 纹理每像素多少米
        self.n1 = self.tex.shape[0] * self.res / 2                    # 最北端世界 n
        self.e0 = -self.tex.shape[1] * self.res / 2                   # 最西端世界 e
        self.obs = self._parse_obstacles(str(g("obstacles")))

        # 同 visual_servo：初始高度给 0，收到第一帧位姿之前不要假设已经飞到 20 m，
        # 否则第一张图是按"20 m 覆盖 23 m 宽"裁的，实际航线才 1 m 高，下游反算全错。
        self.pose = (0.0, 0.0, 0.0)
        self.create_subscription(PoseStamped, str(g("pose_topic")), self.on_pose, 10)
        self.img_pub = self.create_publisher(Image, str(g("image_topic")), qos_profile_sensor_data)
        self.info_pub = self.create_publisher(CameraInfo, "/camera/info", 10)
        # 关键：画面是用「这一帧渲染时的飞机位置」裁出来的。如果下游用自己收到的最新位姿
        # 去反算像素→世界坐标，飞得越快误差越大（实测 1.4 m 位移能带来 1 m 定位漂移），
        # 所以把渲染时刻的位姿单独发出去，让视觉伺服按帧对齐。
        self.frame_pose_pub = self.create_publisher(PoseStamped, "/camera/frame_pose", 10)
        self.create_timer(1.0 / float(g("rate_hz")), self.tick)
        self.get_logger().info(
            f"纹理 {path} {self.tex.shape[1]}×{self.tex.shape[0]} → {self.ground_w} m 宽（{self.res:.4f} m/px），"
            f"FOV {self.fov}°，出 {self.size}×{self.size}")
        if self.obs:
            ob = "  ".join(f"({n:+.1f},{e:+.1f}) r={r:.1f}" for n, e, r in self.obs)
            self.get_logger().info(f"地面障碍 {len(self.obs)} 个：{ob}")

    def _parse_obstacles(self, spec: str) -> list[tuple[float, float, float]]:
        out: list[tuple[float, float, float]] = []
        for piece in spec.split(";"):
            piece = piece.strip()
            if not piece:
                continue
            try:
                parts = [float(x) for x in piece.split(",")]
            except ValueError:
                self.get_logger().warn(f"障碍参数读不懂，已跳过：{piece}")
                continue
            if len(parts) >= 3 and parts[2] > 0.0:
                out.append((parts[0], parts[1], parts[2]))
        return out

    def on_pose(self, msg: PoseStamped) -> None:
        self.pose = (msg.pose.position.x, msg.pose.position.y, msg.pose.position.z)

    def tick(self) -> None:
        n, e, h = self.pose
        h = max(1.0, h)
        img = self.render(n, e, h)
        msg = Image()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "camera"
        msg.height, msg.width = img.shape[:2]
        msg.encoding = "bgr8"
        msg.is_bigendian = 0
        msg.step = img.shape[1] * 3
        msg.data = img.tobytes()
        self.img_pub.publish(msg)

        info = CameraInfo()
        info.header = msg.header
        info.height, info.width = msg.height, msg.width
        f = (self.size / 2) / math.tan(math.radians(self.fov / 2))    # 焦距（像素）
        info.k = [f, 0.0, self.size / 2, 0.0, f, self.size / 2, 0.0, 0.0, 1.0]
        self.info_pub.publish(info)

        fp = PoseStamped()
        fp.header = msg.header
        fp.pose.position.x, fp.pose.position.y, fp.pose.position.z = n, e, h
        self.frame_pose_pub.publish(fp)

    def render(self, n: float, e: float, h: float) -> np.ndarray:
        mpp = (2.0 * h * math.tan(math.radians(self.fov / 2))) / self.size
        half = (2.0 * h * math.tan(math.radians(self.fov / 2))) / 2 / self.res
        # 行 0 = 最北：n 越大 → v 越小
        v = (self.n1 - n) / self.res
        u = (e - self.e0) / self.res
        x0, y0 = int(round(u - half)), int(round(v - half))
        win = max(2, int(round(half * 2)))
        out = np.full((win, win, 3), 40, dtype=np.uint8)
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1 = min(self.tex.shape[1], x0 + win)
        sy1 = min(self.tex.shape[0], y0 + win)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = self.tex[sy0:sy1, sx0:sx1]
        self.mpp = mpp
        img = cv2.resize(out, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
        self._draw_obstacles(img, n, e, mpp)
        return img

    def _draw_obstacles(self, img: np.ndarray, n: float, e: float, mpp: float) -> None:
        """视线内画障碍：深灰圆盘 + 浅灰描边 + 中心十字（刻意用低饱和色，防 YOLO 误检）。"""
        if not self.obs:
            return
        half = self.size / 2.0
        for on, oe, o_r in self.obs:
            cx = half + (oe - e) / mpp
            cy = half - (on - n) / mpp          # 世界北 → 画面上，行号更小
            pr = o_r / mpp
            if cx < -pr or cx > self.size + pr or cy < -pr or cy > self.size + pr:
                continue
            overlay = img.copy()
            cv2.circle(overlay, (int(round(cx)), int(round(cy))), int(round(pr)),
                       (72, 72, 72), -1)
            cv2.addWeighted(overlay, 0.85, img, 0.15, 0, img)
            cv2.circle(img, (int(round(cx)), int(round(cy))), int(round(pr)),
                       (215, 215, 215), 2)
            cv2.drawMarker(img, (int(round(cx)), int(round(cy))), (215, 215, 215),
                           cv2.MARKER_CROSS, max(8, int(pr * 0.6)), 1)


def main() -> None:
    rclpy.init()
    node = GroundCamera()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
