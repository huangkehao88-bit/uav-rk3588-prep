#!/usr/bin/env python3
"""视觉伺服控制器：把检测框变成速度指令，支持多目标逐个巡访。

    订阅  /detections  vision_msgs/Detection2DArray（uav_detector 发的）
    订阅  /uav/pose    geometry_msgs/PoseStamped
    发布  /uav/cmd_vel geometry_msgs/Twist（linear.x=北 linear.y=东）
    发布  /uav/targets geometry_msgs/PoseArray（所有已识别目标的地面坐标，z=类别 id）
    发布  /uav/target  geometry_msgs/PointStamped（当前正在追的那个）

坐标反算（垂直俯视，FOV 已知）：
    mpp = 2·h·tan(FOV/2) / size
    dn = -(cy - size/2)·mpp     # 框在画面上方 → 目标在北
    de =  (cx - size/2)·mpp     # 框在画面右侧 → 目标在东
    目标世界坐标 = (相机 n + dn, 相机 e + de)

多目标：每帧把检测框反算成世界坐标，跟已有轨迹做最近邻匹配（<1.5 m 认为是同一个），
连续 `lost_frames` 帧没匹配上就删掉。按 `target_class` 过滤后，飞最近的未访问目标，
到达（< tolerance）就标记已访问、切下一个；全部访问完悬停。
"""
from __future__ import annotations

import math

import rclpy
from geometry_msgs.msg import PointStamped, PoseArray, PoseStamped, Twist
from rclpy.node import Node
from vision_msgs.msg import Detection2DArray

COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant "
        "stop_sign parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe "
        "backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite bat_glove "
        "skateboard surfboard racket bottle wine_glass cup fork knife spoon bowl banana apple "
        "sandwich orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed "
        "dining_table toilet tv laptop mouse remote keyboard cell_phone microwave oven toaster "
        "sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()


class Track:
    _next_id = 1

    def __init__(self, n: float, e: float, cls: int, score: float) -> None:
        self.id = Track._next_id
        Track._next_id += 1
        self.n, self.e, self.cls, self.score = n, e, cls, score
        self.miss, self.visited, self.updated, self.hits = 0, False, True, 1

    @property
    def name(self) -> str:
        return COCO[self.cls] if 0 <= self.cls < len(COCO) else f"cls{self.cls}"


class VisualServo(Node):
    def __init__(self) -> None:
        super().__init__("visual_servo")
        for name, default in (("fov", 60.0), ("size", 640), ("kv", 0.7), ("vmax", 2.5),
                              ("tolerance", 0.8), ("target_class", ""), ("lost_frames", 8),
                              ("patrol", True), ("control_hz", 10.0), ("report_s", 2.0),
                              ("min_alt", 8.0), ("match_dist", 4.0), ("confirm_hits", 3),
                              ("smooth", 0.35), ("arrive_confirm", 3), ("max_range", 11.0)):
            self.declare_parameter(name, default)
        g = lambda n: self.get_parameter(n).value                     # noqa: E731
        self.fov, self.size = float(g("fov")), int(g("size"))
        self.kv, self.vmax = float(g("kv")), float(g("vmax"))
        self.tol = float(g("tolerance"))
        self.want_cls = str(g("target_class"))
        # 支持 "person,bus" 这种多类别过滤；空串表示不限
        self.want_set = {s.strip() for s in self.want_cls.split(",") if s.strip()}
        # 任务区域半径：纹理只有 ground_w 见方，飞出去画面就全是灰底，
        # YOLO 会在这片灰上编出"目标"，飞机一路追着幻影飞（实测冲到 40 m 外）。
        # 所以超出范围的检测直接丢掉。
        self.max_range = float(g("max_range"))
        self.lost = int(g("lost_frames"))
        self.patrol = bool(g("patrol"))
        # 高度太低时画面只覆盖几米，检测框反算出的地面坐标完全不可信（起飞过程中会刷出几十个假目标），
        # 所以低于这个高度直接不处理。
        self.min_alt = float(g("min_alt"))
        # 大目标（比如 10 m 的巴士）框中心抖 20 px，在 20 m 高度就折合 1.2 m，
        # 关联阈值给小了会把同一辆车反复当成新目标，于是一直"发现新目标"永远走不完。
        self.match_dist = float(g("match_dist"))
        # 新目标要连续出现这么多帧才承认，否则 COCO 图上的花纹会被当成 dog / hair_drier
        self.confirm = int(g("confirm_hits"))
        self.smooth = float(g("smooth"))
        self.arrive_confirm = int(g("arrive_confirm"))
        self.arrive_cnt = 0
        self.done_reported = False

        self.pose = (0.0, 0.0, 20.0)
        self.tracks: list[Track] = []
        self.cur: Track | None = None
        self.n_done = 0

        self.create_subscription(Detection2DArray, "/detections", self.on_det, 10)
        self.create_subscription(PoseStamped, "/uav/pose", self.on_pose, 10)
        # 渲染这一帧时的位姿（比 /uav/pose 更准：像素属于那一帧，不属于"现在"）
        self.cam_pose = None
        self.create_subscription(PoseStamped, "/camera/frame_pose", self.on_cam_pose, 10)
        self.cmd_pub = self.create_publisher(Twist, "/uav/cmd_vel", 10)
        self.tracks_pub = self.create_publisher(PoseArray, "/uav/targets", 10)
        self.cur_pub = self.create_publisher(PointStamped, "/uav/target", 10)
        self.create_timer(1.0 / float(g("control_hz")), self.tick)
        self.create_timer(float(g("report_s")), self.report)
        self.get_logger().info(
            f"视觉伺服：FOV {self.fov}° 尺寸 {self.size} kv={self.kv} vmax={self.vmax} "
            f"tol={self.tol} m 范围±{self.max_range} m 类别={self.want_cls or '任意'} "
            f"patrol={self.patrol}")

    # ---- 输入 -----------------------------------------------------------
    def on_pose(self, msg: PoseStamped) -> None:
        self.pose = (msg.pose.position.x, msg.pose.position.y, msg.pose.position.z)

    def on_cam_pose(self, msg: PoseStamped) -> None:
        self.cam_pose = (msg.pose.position.x, msg.pose.position.y, msg.pose.position.z)

    def on_det(self, msg: Detection2DArray) -> None:
        # 反算像素 → 地面坐标必须用「拍这帧时的位姿」。用最新位姿会有系统性误差：
        # 飞机以 1 m/s 前进、图像链路延迟 ~80 ms，就是 8 cm 偏差；
        # 更狠的是渲染频率/检测频率/控制频率三者不同步，误差会正负交替变成锯齿。
        n_c, e_c, h = self.cam_pose if self.cam_pose is not None else self.pose
        if h < self.min_alt:
            return
        mpp = (2.0 * h * math.tan(math.radians(self.fov / 2))) / self.size
        seen = []
        for d in msg.detections:
            if not d.results:
                continue
            hyp = d.results[0].hypothesis
            try:
                cls = int(hyp.class_id)
            except ValueError:
                continue
            cx = d.bbox.center.position.x
            cy = d.bbox.center.position.y
            dn = -(cy - self.size / 2) * mpp
            de = (cx - self.size / 2) * mpp
            wn, we = n_c + dn, e_c + de
            if abs(wn) > self.max_range or abs(we) > self.max_range:
                continue                     # 画面边缘/纹理外的乱框，不要
            seen.append((wn, we, cls, float(hyp.score)))

        # 最近邻关联：match_dist 内认为同一个目标；新 track 要攒够 confirm 帧才承认
        for t in self.tracks:
            t.updated = False
        for n, e, cls, score in seen:
            best, best_d = None, self.match_dist
            for t in self.tracks:
                if t.cls != cls:
                    continue
                d = math.hypot(t.n - n, t.e - e)
                if d < best_d:
                    best, best_d = t, d
            if best is None:
                self.tracks.append(Track(n, e, cls, score))
            else:
                # 位置做一阶低通：单帧框抖动会在世界坐标上放大成米级跳动，
                # 不平滑的话飞机原地不动也可能被判成"已到达"，或者同一目标被反复重建。
                a = self.smooth
                best.n = best.n + a * (n - best.n)
                best.e = best.e + a * (e - best.e)
                best.score, best.miss = score, 0
                best.updated = True
                best.hits += 1
        for t in self.tracks:
            if not t.updated:
                t.miss += 1
        self.tracks = [t for t in self.tracks if t.miss <= self.lost]

        pa = PoseArray()
        pa.header.stamp = self.get_clock().now().to_msg()
        pa.header.frame_id = "map"
        for t in self.tracks:
            p = PoseStamped().pose
            p.position.x, p.position.y, p.position.z = t.n, t.e, float(t.cls)
            pa.poses.append(p)
        self.tracks_pub.publish(pa)

    # ---- 控制 -----------------------------------------------------------
    def tick(self) -> None:
        n_c, e_c, _ = self.pose
        cand = [t for t in self.tracks
                if (not self.want_set or t.name in self.want_set) and t.hits >= self.confirm]
        if self.patrol:
            cand = [t for t in cand if not t.visited]
        if not cand:
            self.cmd_pub.publish(Twist())
            # 巡访结束不要静默停住，明确打一条收工日志，否则看起来像卡死
            if self.patrol and self.n_done > 0 and not self.done_reported:
                self.get_logger().info(f"=== 巡检完成：{self.n_done} 个目标全部到达，悬停待命 ===")
                self.done_reported = True
            return
        if self.cur is None or self.cur not in cand:
            self.cur = min(cand, key=lambda t: math.hypot(t.n - n_c, t.e - e_c))
            self.get_logger().info(f"目标 #{self.cur.id} {self.cur.name} @ "
                                   f"({self.cur.n:+.1f},{self.cur.e:+.1f}) 距离 "
                                   f"{math.hypot(self.cur.n - n_c, self.cur.e - e_c):.1f} m")

        dn, de = self.cur.n - n_c, self.cur.e - e_c
        dist = math.hypot(dn, de)
        if dist < self.tol:
            # 要连续 arrive_confirm 帧都在圈内才算到，否则目标位置抖一下就会假到达
            self.arrive_cnt += 1
            if self.arrive_cnt >= self.arrive_confirm:
                self.cur.visited = True
                self.n_done += 1
                self.arrive_cnt = 0
                self.get_logger().info(f"✓ 到达 #{self.cur.id} {self.cur.name}（累计 {self.n_done} 个）")
                self.cur = None
                self.cmd_pub.publish(Twist())
                return
        else:
            self.arrive_cnt = 0

        # 远距离先按 vmax 走，进入 2 m 内改为按距离比例减速，避免过冲
        speed = min(self.vmax, self.kv * dist) if dist > 2.0 else min(self.vmax, 0.55 * dist)
        cmd = Twist()
        cmd.linear.x = speed * dn / dist
        cmd.linear.y = speed * de / dist
        self.cmd_pub.publish(cmd)

        pt = PointStamped()
        pt.header.stamp = self.get_clock().now().to_msg()
        pt.header.frame_id = "map"
        pt.point.x, pt.point.y, pt.point.z = self.cur.n, self.cur.e, 0.0
        self.cur_pub.publish(pt)

    def report(self) -> None:
        n_c, e_c, h = self.pose
        if not self.tracks:
            self.get_logger().info(f"机位 ({n_c:+.1f},{e_c:+.1f}) h={h:.1f} | 无目标")
            return
        s = "  ".join(f"#{t.id}{t.name}({t.n:+.1f},{t.e:+.1f}){'✓' if t.visited else ''}"
                      for t in self.tracks)
        self.get_logger().info(f"机位 ({n_c:+.1f},{e_c:+.1f}) h={h:.1f} | {len(self.tracks)} 个目标：{s}")


def main() -> None:
    rclpy.init()
    node = VisualServo()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()




