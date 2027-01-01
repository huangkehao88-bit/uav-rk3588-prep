#!/usr/bin/env python3
"""给仿真相机画面叠加真实相机的退化效应。

Gazebo 的相机是理想针孔模型：无模糊、无卷帘、无畸变、无噪声。真实无人机上
这四样全有，而且正是视觉算法在真机上崩掉的主要原因。这个节点把它们加回去，
让仿真画面接近真实相机拍出来的样子，从而能测出「算法在什么条件下会崩」。

两种用法：

1) 当 ROS2 节点，挂在 /camera 后面实时处理
       python3 camera_effects.py
       python3 camera_effects.py --blur-len 12 --rolling 0.5 --dist-k1 -0.3 --noise 5

2) 离线跑单张图，用来确认参数长什么样（不需要 Gazebo）
       python3 camera_effects.py --offline 图.jpg --out 输出.jpg
       python3 camera_effects.py --offline 图.jpg --out 输出.jpg --blur-len 20 --rolling 0.8

四类效应，按真实成像链的顺序施加（先运动模糊、再卷帘、再畸变、最后噪声）：

  运动模糊   —— 线状卷积核，模拟曝光期间的相对运动
  卷帘快门   —— 逐行时间偏移，画面整体出现剪切，模拟 CMOS 逐行读出
  镜头畸变   —— 径向畸变模型，k1/k2 可设，广角镜头通常是桶形（k1 为负）
  传感器噪声 —— 高斯读出噪声 + 散粒噪声（暗处噪声比亮处明显）

依赖：rclpy、numpy、cv2。不用 cv_bridge。
"""

import argparse
import sys

import cv2
import numpy as np


# ================================================================ 效应函数
# 全部是纯函数，节点和离线测试共用同一份实现

def motion_blur(img, length, angle_deg):
    """沿 angle_deg 方向做线状模糊。length 是核长度（像素）。"""
    n = int(round(length))
    if n < 2:
        return img
    size = n if n % 2 == 1 else n + 1
    kernel = np.zeros((size, size), dtype=np.float32)
    kernel[size // 2, :] = 1.0
    rot = cv2.getRotationMatrix2D((size / 2 - 0.5, size / 2 - 0.5), angle_deg, 1.0)
    kernel = cv2.warpAffine(kernel, rot, (size, size))
    s = kernel.sum()
    if s <= 0:
        return img
    kernel /= s
    return cv2.filter2D(img, -1, kernel)


def rolling_shutter(img, strength):
    """逐行水平剪切。

    strength 是画面底行相对顶行的水平位移，按画面宽度的比例算。
    Gazebo 每帧渲染的是完整一帧，这里模拟的是「同一帧内不同行曝光时刻不同」
    造成的一惯性剪切——无人机横滚或偏航时最明显，画面会歪成平行四边形，
    静止时看不出来（真实卷帘也一样）。
    """
    if strength <= 0:
        return img
    h, w = img.shape[:2]
    rows = np.arange(h, dtype=np.float32)
    shift = (rows / h) * strength * w
    mapx = np.arange(w, dtype=np.float32)[None, :] - shift[:, None]
    mapx = np.broadcast_to(mapx, (h, w)).astype(np.float32)
    mapy = np.broadcast_to(rows[:, None], (h, w)).astype(np.float32)
    return cv2.remap(
        img, mapx, mapy, interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def distort(img, k1, k2, cache=None):
    """径向畸变。k1/k2 为负是桶形（广角），为正是枕形。

    cache 是个 dict，传进来可以复用已算好的重映射表，避免每帧重算。
    """
    if abs(k1) < 1e-6 and abs(k2) < 1e-6:
        return img
    h, w = img.shape[:2]
    if cache is None:
        cache = {}
    key = (w, h, round(k1, 4), round(k2, 4))
    if key not in cache:
        cx, cy = w / 2.0, h / 2.0
        # 假设水平视场约 90°，于是 fx = w/2
        fx = fy = w / 2.0
        xs = (np.arange(w, dtype=np.float32) - cx) / fx
        ys = (np.arange(h, dtype=np.float32) - cy) / fy
        xx, yy = np.meshgrid(xs, ys)
        r2 = xx * xx + yy * yy
        factor = 1.0 + k1 * r2 + k2 * r2 * r2
        cache[key] = (
            (xx * factor * fx + cx).astype(np.float32),
            (yy * factor * fy + cy).astype(np.float32),
        )
    mapx, mapy = cache[key]
    return cv2.remap(
        img, mapx, mapy, interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0),
    )


def sensor_noise(img, sigma):
    """高斯读出噪声 + 散粒噪声。暗部噪声比亮部更明显。"""
    if sigma <= 0:
        return img
    f = img.astype(np.float32)
    f += np.random.normal(0, sigma, f.shape).astype(np.float32)
    lum = f.mean(axis=2, keepdims=True) if f.ndim == 3 else f
    f += (
        np.random.normal(0, 1, f.shape).astype(np.float32)
        * np.sqrt(np.maximum(lum, 0))
        * 0.05
    )
    return np.clip(f, 0, 255).astype(np.uint8)


def apply_all(img, *, blur_len=0, blur_angle=0, rolling=0,
              k1=0, k2=0, noise=0, cache=None):
    """按真实成像链顺序施加全部效应。"""
    if blur_len > 2:
        img = motion_blur(img, blur_len, blur_angle)
    if rolling > 0:
        img = rolling_shutter(img, rolling)
    if abs(k1) > 1e-6 or abs(k2) > 1e-6:
        img = distort(img, k1, k2, cache)
    if noise > 0:
        img = sensor_noise(img, noise)
    return img


# ================================================================ 离线模式

def run_offline(args):
    img = cv2.imread(args.offline)
    if img is None:
        sys.exit(f"读不了图：{args.offline}")

    out = apply_all(
        img,
        blur_len=args.blur_len, blur_angle=args.blur_angle,
        rolling=args.rolling, k1=args.dist_k1, k2=args.dist_k2,
        noise=args.noise,
    )
    cv2.imwrite(args.out, out)

    print(f"输入 {args.offline}  {img.shape[1]}x{img.shape[0]}")
    print(f"  模糊       {args.blur_len} px @ {args.blur_angle}°")
    print(f"  卷帘       {args.rolling}")
    print(f"  畸变       k1={args.dist_k1} k2={args.dist_k2}")
    print(f"  噪声       sigma={args.noise}")
    print(f"输出 {args.out}")


# ================================================================ ROS2 节点

class CameraEffectsNode:
    """延迟导入 rclpy，这样离线模式不装 ROS2 也能跑。"""

    @staticmethod
    def make(args):
        import rclpy
        from rclpy.node import Node
        from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
        from sensor_msgs.msg import Image

        class _Node(Node):
            def __init__(self):
                super().__init__("camera_effects")
                for name in ("blur_len", "blur_angle", "rolling",
                             "dist_k1", "dist_k2", "noise"):
                    self.declare_parameter(name, None)

                qos = QoSProfile(
                    reliability=ReliabilityPolicy.BEST_EFFORT,
                    history=HistoryPolicy.KEEP_LAST, depth=1,
                )
                self.qos = qos
                self.Image = Image
                self.sub = self.create_subscription(
                    Image, args.input, self.on_image, qos
                )
                self.pub = self.create_publisher(Image, args.output, qos)
                self._cache = {}
                self._frames = 0
                self.get_logger().info(
                    f"相机效应节点 {args.input} -> {args.output} | "
                    f"模糊 {args.blur_len}px@{args.blur_angle}° "
                    f"卷帘 {args.rolling} 畸变 k1={args.dist_k1} "
                    f"噪声 sigma={args.noise}"
                )

            def _p(self, name, default):
                v = self.get_parameter(name).value
                return default if v is None else v

            def on_image(self, msg):
                Image = self.Image
                if msg.encoding not in ("rgb8", "bgr8"):
                    self.get_logger().warn(f"不支持 encoding {msg.encoding}")
                    return
                h, w = msg.height, msg.width
                buf = np.frombuffer(msg.data, dtype=np.uint8)
                ch = msg.step // w
                img = buf.reshape(h, w, ch)
                if msg.encoding == "rgb8":
                    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
                img = np.ascontiguousarray(img)

                img = apply_all(
                    img,
                    blur_len=self._p("blur_len", args.blur_len),
                    blur_angle=self._p("blur_angle", args.blur_angle),
                    rolling=self._p("rolling", args.rolling),
                    k1=self._p("dist_k1", args.dist_k1),
                    k2=self._p("dist_k2", args.dist_k2),
                    noise=self._p("noise", args.noise),
                    cache=self._cache,
                )

                if msg.encoding == "rgb8":
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                img = np.ascontiguousarray(img)

                out = Image()
                out.header = msg.header
                out.height, out.width = img.shape[:2]
                out.encoding = msg.encoding
                out.is_bigendian = msg.is_bigendian
                out.step = out.width * img.shape[2]
                out.data = img.tobytes()
                self.pub.publish(out)

                self._frames += 1
                if self._frames % 50 == 0:
                    self.get_logger().info(f"已处理 {self._frames} 帧")

        return _Node()


def run_node(args):
    import rclpy

    rclpy.init()
    node = CameraEffectsNode.make(args)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


# ================================================================ 入口

def main():
    ap = argparse.ArgumentParser(description="给仿真相机加真实效应")
    ap.add_argument("--offline", help="离线模式：输入图片路径（不启动 ROS2）")
    ap.add_argument("--out", default="camera_effects_out.jpg", help="离线模式输出路径")
    ap.add_argument("--input", default="/camera", help="节点模式：输入话题")
    ap.add_argument("--output", default="/camera_degraded", help="节点模式：输出话题")
    ap.add_argument("--blur-len", type=float, default=5.0, help="运动模糊长度（像素），0 关闭")
    ap.add_argument("--blur-angle", type=float, default=0.0, help="模糊方向（度）")
    ap.add_argument("--rolling", type=float, default=0.02, help="卷帘强度，0 关闭")
    ap.add_argument("--dist-k1", type=float, default=-0.10, help="径向畸变 k1，负为桶形")
    ap.add_argument("--dist-k2", type=float, default=0.0, help="径向畸变 k2")
    ap.add_argument("--noise", type=float, default=1.5, help="噪声 sigma，0 关闭")
    args = ap.parse_args()

    if args.offline:
        run_offline(args)
    else:
        run_node(args)


if __name__ == "__main__":
    main()
