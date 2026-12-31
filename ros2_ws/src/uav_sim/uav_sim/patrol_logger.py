#!/usr/bin/env python3
"""巡检记录器：把飞行轨迹、目标和障碍画在地面纹理上，每 5 秒落一次盘。

    /uav/pose       飞行轨迹
    /uav/targets    已识别目标（PoseArray，z 存的是类别 id）
    /uav/target     当前正在追的目标

产出（默认 /tmp/servo_ros/）：
    patrol_track.png    轨迹 + 目标点 + 障碍圆（绿=起点 红=终点 黄圈=目标 灰盘=障碍）
    patrol_summary.json 轨迹点数、目标数、覆盖距离、**到障碍的最小余量**

为什么要自己算贴障余量：控制器里的余量是它「以为」的（用 /uav/pose），
记录器用的是同一条轨迹再算一遍，两边对上才说明数据没串。

为什么单独一个节点：可视化不该塞进控制器。真机上也一样，
飞控链路和"给人看的记录"是两条不相关的关注点。
"""
from __future__ import annotations

import json
import math

import cv2
import numpy as np
import rclpy
from geometry_msgs.msg import PointStamped, PoseArray, PoseStamped
from rclpy.node import Node

COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant "
        "stop_sign parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe "
        "backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite bat_glove "
        "skateboard surfboard racket bottle wine_glass cup fork knife spoon bowl banana apple "
        "sandwich orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed "
        "dining_table toilet tv laptop mouse remote keyboard cell_phone microwave oven toaster "
        "sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()


class PatrolLogger(Node):
    def __init__(self) -> None:
        super().__init__("patrol_logger")
        self.declare_parameter("out_dir", "/tmp/servo_ros")
        self.declare_parameter("texture", "")
        self.declare_parameter("ground_w", 24.0)
        self.declare_parameter("save_s", 5.0)
        self.declare_parameter("obstacles", "")
        out = str(self.get_parameter("out_dir").value)
        self.out = out
        import os
        os.makedirs(out, exist_ok=True)

        tex_path = str(self.get_parameter("texture").value)
        self.tex = cv2.imread(tex_path) if tex_path else None
        self.ground_w = float(self.get_parameter("ground_w").value)
        self.res = (self.ground_w / self.tex.shape[1]) if self.tex is not None else 0.025
        self.n1 = (self.tex.shape[0] * self.res / 2) if self.tex is not None else 0.0
        self.e0 = (-self.tex.shape[1] * self.res / 2) if self.tex is not None else 0.0
        self.obs = self._parse_obstacles(str(self.get_parameter("obstacles").value))

        self.track: list[tuple[float, float]] = []
        self.targets: list[tuple[float, float, int]] = []
        self.cur: tuple[float, float] | None = None

        self.create_subscription(PoseStamped, "/uav/pose", self.on_pose, 10)
        self.create_subscription(PoseArray, "/uav/targets", self.on_targets, 10)
        self.create_subscription(PointStamped, "/uav/target", self.on_cur, 10)
        self.create_timer(float(self.get_parameter("save_s").value), self.save)
        self.get_logger().info(f"记录器就绪，输出到 {self.out}（每 "
                               f"{self.get_parameter('save_s').value:.0f} s 落盘一次）")
        if self.obs:
            ob = "  ".join(f"({n:+.1f},{e:+.1f}) r={r:.1f}" for n, e, r in self.obs)
            self.get_logger().info(f"同时记录贴障余量，障碍：{ob}")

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
        p = (msg.pose.position.x, msg.pose.position.y)
        if not self.track or math.hypot(p[0] - self.track[-1][0], p[1] - self.track[-1][1]) > 0.05:
            self.track.append(p)

    def on_targets(self, msg: PoseArray) -> None:
        self.targets = [(p.position.x, p.position.y, int(p.position.z)) for p in msg.poses]

    def on_cur(self, msg: PointStamped) -> None:
        self.cur = (msg.point.x, msg.point.y)

    def save(self) -> None:
        if not self.track:
            return
        summary = {
            "n_points": len(self.track),
            "n_targets": len(self.targets),
            "start": self.track[0],
            "end": self.track[-1],
            "path_len_m": round(sum(math.hypot(self.track[i][0] - self.track[i - 1][0],
                                               self.track[i][1] - self.track[i - 1][1])
                                    for i in range(1, len(self.track))), 2),
            "targets": [{"cls": COCO[c] if 0 <= c < len(COCO) else str(c),
                         "n": round(n, 2), "e": round(e, 2)} for n, e, c in self.targets],
        }
        if self.obs:
            best, best_at = 1e9, (0.0, 0.0)
            for n, e in self.track:
                for on, oe, o_r in self.obs:
                    clear = math.hypot(n - on, e - oe) - o_r
                    if clear < best:
                        best, best_at = clear, (n, e)
            summary["obstacles"] = [{"n": round(n, 2), "e": round(e, 2), "r": round(r, 2)}
                                    for n, e, r in self.obs]
            summary["min_clear_m"] = round(best, 2)
            summary["min_clear_at"] = [round(best_at[0], 2), round(best_at[1], 2)]
            summary["crossed_obstacle"] = bool(best < 0.0)
        with open(f"{self.out}/patrol_summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        if self.tex is None:
            return
        img = self.tex.copy()

        def w2p(n: float, e: float) -> tuple[int, int]:
            return int((e - self.e0) / self.res), int((self.n1 - n) / self.res)

        for on, oe, o_r in self.obs:
            pr = max(4, int(round(o_r / self.res)))
            cv2.circle(img, w2p(on, oe), pr, (95, 95, 95), -1)
            cv2.circle(img, w2p(on, oe), pr, (35, 35, 35), 3)
            cv2.putText(img, f"OBST r={o_r:.1f}m", (w2p(on, oe)[0] - pr, w2p(on, oe)[1] - pr - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, (35, 35, 35), 2)

        if len(self.track) > 1:
            pts = np.array([w2p(n, e) for n, e in self.track], dtype=np.int32)
            cv2.polylines(img, [pts], False, (0, 90, 255), 3)
        cv2.circle(img, w2p(*self.track[0]), 9, (0, 200, 0), -1)
        cv2.circle(img, w2p(*self.track[-1]), 9, (0, 0, 255), -1)
        for n, e, c in self.targets:
            cv2.circle(img, w2p(n, e), 17, (0, 255, 255), 2)
            cv2.putText(img, COCO[c] if 0 <= c < len(COCO) else str(c),
                        (w2p(n, e)[0] + 20, w2p(n, e)[1] + 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        if self.cur is not None:
            cv2.drawMarker(img, w2p(*self.cur), (255, 0, 255), cv2.MARKER_STAR, 26, 3)
        line = f"pts={len(self.track)} targets={len(self.targets)} " \
               f"end=({self.track[-1][0]:+.1f},{self.track[-1][1]:+.1f})"
        if "min_clear_m" in summary:
            line += f" min_clear={summary['min_clear_m']:+.2f}m"
        cv2.putText(img, line, (12, img.shape[0] - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imwrite(f"{self.out}/patrol_track.png", img)


def main() -> None:
    rclpy.init()
    node = PatrolLogger()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.save()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
