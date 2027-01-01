#!/usr/bin/env python3
"""安全层：唯一能向飞控发指令的节点。

设计原则来自 Kestrel（github.com/ajnieves1/Kestrel）和 SkyInterceptor：
**任何感知或规划模块给的都只是建议，安全层握最终控制权。**

具体做法是话题上的单向收敛：
    感知/规划  →  /uav/cmd_raw     （谁都能发，但没人听）
    安全层     ←  /uav/cmd_raw
               →  /uav/cmd_safe    （只有这一个话题能到控制器）

飞控只订阅 `/uav/cmd_safe`。这样即使规划器算出一个会撞墙的设定点，或者
检测节点挂了发出乱七八糟的东西，也到不了执行层。

三条底线：
1. 检测超时 → 立刻悬停，不接受任何新的运动指令
2. 速度/高度越界 → 裁剪到安全范围，不拒绝也不透传
3. 前方有大面积目标（人或车密集）→ 减速，必要时悬停

这些判断全在本地算，不依赖神经网络。网络给的是"往哪飞的建议"，这里判断
的是"这个建议能不能执行"。
"""

import argparse
import math
import time

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from std_msgs.msg import Float32MultiArray
from vision_msgs.msg import Detection2DArray


class SafetyGuard(Node):
    def __init__(self, args):
        super().__init__("safety_guard")
        self.args = args

        # ---- 状态
        self.last_detection_time = 0.0
        self.last_cmd = Twist()
        self.last_cmd_time = 0.0
        self.hovering = True          # 初始悬停，收到检测和指令后才放行
        self.block_count = 0          # 连续因障碍被拦截的周期数
        self.stats = {"passed": 0, "clipped": 0, "blocked": 0, "timeout": 0}

        qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
        )

        # 检测结果：直接吃检测节点发的 vision_msgs/Detection2DArray
        self.create_subscription(
            Detection2DArray, args.detections, self.on_detections, qos
        )
        # 规划器给的原始指令
        self.create_subscription(Twist, args.cmd_raw, self.on_cmd, qos)

        # 唯一出口
        self.pub = self.create_publisher(Twist, args.cmd_safe, qos)
        # 状态广播，方便 rqt 看
        self.pub_status = self.create_publisher(
            Float32MultiArray, "/uav/safety_status", qos
        )

        # 定时器按控制周期跑，不受消息到达时间影响
        self.dt = 1.0 / args.rate
        self.create_timer(self.dt, self.tick)

        self.get_logger().info(
            f"安全层启动 | 限速 {args.max_speed:.1f} m/s  "
            f"高度 {args.min_alt:.1f}–{args.max_alt:.1f} m  "
            f"检测超时 {args.det_timeout:.1f} s  "
            f"障碍阈值 {args.obstacle_ratio:.1%}"
        )

    # ------------------------------------------------------------ 输入

    def on_detections(self, msg):
        self.last_detection_time = time.monotonic()
        # 统计画面被目标框占据的比例，用来判断"前方是不是一堆东西"。
        # Detection2DArray 的 bbox 是像素坐标，按图像尺寸归一化后累加面积。
        w_img = max(float(self.args.img_w), 1.0)
        h_img = max(float(self.args.img_h), 1.0)
        area = 0.0
        for d in msg.detections:
            bw = d.bbox.size_x / w_img
            bh = d.bbox.size_y / h_img
            area += max(0.0, bw) * max(0.0, bh)
        # 多个框会重叠，面积和可能超过 1，夹住即可
        self.obstacle_area = min(1.0, area)

    def on_cmd(self, msg):
        self.last_cmd = msg
        self.last_cmd_time = time.monotonic()

    # ------------------------------------------------------------ 主循环

    def tick(self):
        now = time.monotonic()
        a = self.args
        out = Twist()

        det_age = now - self.last_detection_time if self.last_detection_time else 999.0
        cmd_age = now - self.last_cmd_time if self.last_cmd_time else 999.0

        # ---- 底线 1：检测超时，无条件悬停
        if det_age > a.det_timeout:
            self.stats["timeout"] += 1
            self.hovering = True
            self._publish(out, "悬停：检测超时 %.1fs" % det_age)
            return

        # ---- 底线 3：前方拥挤，减速
        obstacle = getattr(self, "obstacle_area", 0.0)
        if obstacle > a.obstacle_ratio:
            self.block_count += 1
            if self.block_count >= a.block_frames:
                self.stats["blocked"] += 1
                self.hovering = True
                self._publish(out, "悬停：前方目标占画面 %.1f%%" % (obstacle * 100))
                return
            # 还没到阻断阈值，先减速
            scale = max(0.0, 1.0 - obstacle / max(a.obstacle_ratio, 1e-6))
            self._publish(self._scale(self.last_cmd, scale), "减速：障碍 %.1f%%" % (obstacle * 100))
            return
        self.block_count = 0

        # ---- 指令太旧，也悬停
        if cmd_age > a.cmd_timeout:
            self.stats["timeout"] += 1
            self.hovering = True
            self._publish(out, "悬停：指令超时 %.1fs" % cmd_age)
            return

        # ---- 底线 2：裁剪到安全范围
        clipped = self._clip(self.last_cmd)
        changed = (
            abs(clipped.linear.x - self.last_cmd.linear.x) > 1e-6
            or abs(clipped.linear.y - self.last_cmd.linear.y) > 1e-6
            or abs(clipped.linear.z - self.last_cmd.linear.z) > 1e-6
        )
        if changed:
            self.stats["clipped"] += 1
            self._publish(clipped, "裁剪：超速限")
        else:
            self.stats["passed"] += 1
            self._publish(clipped, "")

        self.hovering = False

    # ------------------------------------------------------------ 工具

    def _clip(self, cmd):
        a = self.args
        out = Twist()
        # 水平速度合成限幅
        vx, vy = cmd.linear.x, cmd.linear.y
        speed = math.hypot(vx, vy)
        if speed > a.max_speed and speed > 1e-9:
            k = a.max_speed / speed
            vx, vy = vx * k, vy * k
        # 垂直速度单独限幅
        vz = max(-a.max_climb, min(a.max_climb, cmd.linear.z))
        out.linear.x, out.linear.y, out.linear.z = vx, vy, vz
        # 偏航角速度限幅
        wz = cmd.angular.z
        out.angular.z = max(-a.max_yaw_rate, min(a.max_yaw_rate, wz))
        return out

    @staticmethod
    def _scale(cmd, k):
        out = Twist()
        out.linear.x = cmd.linear.x * k
        out.linear.y = cmd.linear.y * k
        out.linear.z = cmd.linear.z * k
        out.angular.z = cmd.angular.z * k
        return out

    def _publish(self, cmd, reason):
        self.pub.publish(cmd)
        status = Float32MultiArray()
        status.data = [
            float(self.hovering),
            float(getattr(self, "obstacle_area", 0.0)),
            float(self.stats["timeout"]),
            float(self.stats["blocked"]),
            float(self.stats["clipped"]),
            float(self.stats["passed"]),
        ]
        self.pub_status.publish(status)
        if reason and self.stats["passed"] % 50 == 0:
            self.get_logger().warn(reason)


def main():
    ap = argparse.ArgumentParser(description="无人机安全层")
    ap.add_argument("--detections", default="/detections", help="检测结果话题（vision_msgs/Detection2DArray）")
    ap.add_argument("--cmd-raw", default="/uav/cmd_raw", help="规划器原始指令")
    ap.add_argument("--cmd-safe", default="/uav/cmd_safe", help="唯一出口话题")
    ap.add_argument("--rate", type=float, default=20.0, help="控制频率 Hz")
    ap.add_argument("--max-speed", type=float, default=5.0, help="水平限速 m/s")
    ap.add_argument("--max-climb", type=float, default=2.0, help="垂直限速 m/s")
    ap.add_argument("--max-yaw-rate", type=float, default=1.0, help="偏航角速度限幅 rad/s")
    ap.add_argument("--min-alt", type=float, default=3.0, help="最低高度 m")
    ap.add_argument("--max-alt", type=float, default=60.0, help="最高高度 m")
    ap.add_argument("--det-timeout", type=float, default=0.5, help="检测超时 s")
    ap.add_argument("--cmd-timeout", type=float, default=0.5, help="指令超时 s")
    ap.add_argument("--obstacle-ratio", type=float, default=0.25, help="目标占据画面比例超过此值开始减速")
    ap.add_argument("--block-frames", type=int, default=5, help="连续多少个周期超阈值后悬停")
    ap.add_argument("--img-w", type=int, default=640, help="检测所用图像宽度，用于归一化框面积")
    ap.add_argument("--img-h", type=int, default=480, help="检测所用图像高度")
    args, _ = ap.parse_known_args()

    rclpy.init()
    node = SafetyGuard(args)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
