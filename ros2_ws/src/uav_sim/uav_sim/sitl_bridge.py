#!/usr/bin/env python3
"""MAVLink ↔ ROS2 桥：SITL 的位姿进 ROS2，ROS2 的速度指令进 SITL。

话题：
    发布  /uav/pose    geometry_msgs/PoseStamped   x=北(m) y=东(m) z=相对高度(m)
    发布  /uav/status  std_msgs/String             "GUIDED armed alt=19.6"
    订阅  /uav/cmd_vel geometry_msgs/Twist         linear.x=北向速度 linear.y=东向速度

为什么不用 mavros：这台 8 GB 虚拟机装 mavros 会带进一大串依赖，
而这里只需要「位姿 + 速度」两条，pymavlink 三十行就够，还能顺便把 SITL 的坑
（只发心跳、EKF 没 ready 不能 arm）处理在同一个状态机里。

状态机（timer 20 Hz 推进，不会卡住节点）：
    WAIT_EKF → GUIDED → ARM → TAKEOFF → FLYING
"""
from __future__ import annotations

import time

import rclpy
from geometry_msgs.msg import PoseStamped, Twist
from rclpy.node import Node
from std_msgs.msg import String
from pymavlink import mavutil

TYPE_MASK_VEL = 0b0000111111000111        # 只启用 vx/vy/vz
MODE_NAMES = {0: "STABILIZE", 2: "ALT_HOLD", 3: "AUTO", 4: "GUIDED", 5: "LOITER", 6: "RTL", 9: "LAND"}


class SitlBridge(Node):
    def __init__(self) -> None:
        super().__init__("sitl_bridge")
        for name, default in (("conn", "tcp:127.0.0.1:5760"), ("alt", 20.0),
                              ("auto_takeoff", True), ("loop_hz", 20.0),
                              ("use_sim_time_from_sitl", False)):
            self.declare_parameter(name, default)
        g = lambda n: self.get_parameter(n).value                    # noqa: E731
        self.alt_target = float(g("alt"))
        self.auto_takeoff = bool(g("auto_takeoff"))

        self.get_logger().info(f"连接 {g('conn')} …")
        self.m = mavutil.mavlink_connection(str(g("conn")), source_system=255, source_component=190)
        if self.m.wait_heartbeat(timeout=20) is None:
            raise RuntimeError("20 s 内没收到心跳，SITL 起了吗？（tmux new-session -d -s sitl ...）")

        # SITL 不请求数据流就只发 1 Hz 心跳，位置一条都没有
        for sid, rate in ((mavutil.mavlink.MAV_DATA_STREAM_POSITION, 20),
                          (mavutil.mavlink.MAV_DATA_STREAM_EXTENDED_STATUS, 4)):
            self.m.mav.request_data_stream_send(self.m.target_system, self.m.target_component,
                                                sid, rate, 1)
        self.m.mav.param_set_send(self.m.target_system, self.m.target_component,
                                  b"ARMING_CHECK", 0.0, mavutil.mavlink.MAV_PARAM_TYPE_INT32)

        self.pose = {"n": 0.0, "e": 0.0, "alt": 0.0, "armed": False, "mode": "?"}
        self.cmd = (0.0, 0.0)
        self.state = "WAIT_EKF"
        self.t_state = time.time()

        self.pose_pub = self.create_publisher(PoseStamped, "/uav/pose", 10)
        self.status_pub = self.create_publisher(String, "/uav/status", 10)
        self.create_subscription(Twist, "/uav/cmd_vel", self.on_cmd, 10)

        self.create_timer(1.0 / float(g("loop_hz")), self.tick)
        self.get_logger().info(f"桥已就绪，目标高度 {self.alt_target} m（auto_takeoff={self.auto_takeoff}）")

    # ---- 订阅 -----------------------------------------------------------
    def on_cmd(self, msg: Twist) -> None:
        self.cmd = (float(msg.linear.x), float(msg.linear.y))       # 北 / 东

    # ---- 主循环 ---------------------------------------------------------
    def tick(self) -> None:
        self.drain()
        self.advance_state()

        if self.state == "FLYING":
            vn, ve = self.cmd
            self.m.mav.set_position_target_local_ned_send(
                0, self.m.target_system, self.m.target_component,
                mavutil.mavlink.MAV_FRAME_LOCAL_NED, TYPE_MASK_VEL,
                0, 0, 0, vn, ve, 0, 0, 0, 0, 0, 0)

        ps = PoseStamped()
        ps.header.stamp = self.get_clock().now().to_msg()
        ps.header.frame_id = "map"
        ps.pose.position.x = self.pose["n"]
        ps.pose.position.y = self.pose["e"]
        ps.pose.position.z = self.pose["alt"]
        ps.pose.orientation.w = 1.0
        self.pose_pub.publish(ps)

        self.status_pub.publish(String(data=f"{self.pose['mode']} "
                                            f"{'armed' if self.pose['armed'] else 'disarmed'} "
                                            f"alt={self.pose['alt']:.1f} state={self.state}"))

    def drain(self) -> None:
        while True:
            msg = self.m.recv_match(type=["HEARTBEAT", "LOCAL_POSITION_NED", "GLOBAL_POSITION_INT",
                                          "STATUSTEXT", "COMMAND_ACK"], blocking=False)
            if msg is None:
                return
            t = msg.get_type()
            if t == "LOCAL_POSITION_NED":
                self.pose["n"], self.pose["e"] = msg.x, msg.y
            elif t == "GLOBAL_POSITION_INT":
                self.pose["alt"] = msg.relative_alt / 1000.0
            elif t == "HEARTBEAT":
                self.pose["armed"] = bool(msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
                self.pose["mode"] = MODE_NAMES.get(msg.custom_mode, str(msg.custom_mode))
            elif t == "STATUSTEXT":
                self.get_logger().info(f"飞控: {msg.text}")

    def advance_state(self) -> None:
        now = time.time()
        if self.state == "WAIT_EKF":
            if self.pose["alt"] is not None and now - self.t_state > 3.0:
                self.m.set_mode("GUIDED")
                self.state, self.t_state = "GUIDED", now
        elif self.state == "GUIDED":
            if self.pose["mode"] == "GUIDED":
                self.m.arducopter_arm()
                self.state, self.t_state = "ARM", now
            elif now - self.t_state > 15:
                self.m.set_mode("GUIDED")                            # 没切成功就再来一次
                self.t_state = now
        elif self.state == "ARM":
            if self.pose["armed"]:
                self.get_logger().info("已解锁")
                if not self.auto_takeoff:
                    self.state = "FLYING"
                    return
                self.m.mav.command_long_send(self.m.target_system, self.m.target_component,
                                             mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0,
                                             0, 0, 0, 0, 0, 0, self.alt_target)
                self.state, self.t_state = "TAKEOFF", now
            elif now - self.t_state > 3.0:
                self.m.arducopter_arm()                              # EKF 没 ready 时会被拒，重试
                self.t_state = now
        elif self.state == "TAKEOFF":
            if self.pose["alt"] >= self.alt_target - 0.6:
                self.get_logger().info(f"到达 {self.pose['alt']:.1f} m，进入 FLYING")
                self.state = "FLYING"
            elif now - self.t_state > 5.0:                           # 丢包时补发
                self.m.mav.command_long_send(self.m.target_system, self.m.target_component,
                                             mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0,
                                             0, 0, 0, 0, 0, 0, self.alt_target)
                self.t_state = now
            elif now - self.t_state > 60.0:
                self.get_logger().error("60 s 没起飞，放弃")


def main() -> None:
    rclpy.init()
    node = SitlBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
