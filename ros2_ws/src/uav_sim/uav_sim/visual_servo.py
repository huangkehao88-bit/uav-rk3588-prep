#!/usr/bin/env python3
"""视觉伺服控制器：把检测框变成速度指令，支持多目标逐个巡访 + 圆柱障碍避让。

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

避让（`avoid:=true`）：障碍是竖直圆柱（参数 `obstacles="n,e,r;n,e,r"`），
俯视下等价于平面圆。控制律 = 朝目标的引力 + 靠近时的径向斥力 + 切向分量：

    引力  g  = 单位向量(目标 - 机位)
    斥力  p  = k_rep · (1 - surf/R) · 单位向量(机位 - 障碍)，surf = |机位-障碍| - r
    切向  t  = 垂直于"远离方向"的单位向量，方向按与 g 的点积选；正对时固定右绕
    指令  v  = normalize(g + p + tangential·t) · speed · 0.85

只有"挡在去路上"的障碍才施力（障碍方向与目标方向同侧），否则在起点附近会被
背后的障碍推着原地打转。切向分量是必须的：纯引力+斥力在正对障碍时会精确抵消，
形成局部极小，飞机停在离障碍 1 m 的地方不动——这是势场法最经典的坑。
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
                              ("smooth", 0.35), ("arrive_confirm", 3), ("max_range", 11.0),
                              ("avoid", True), ("obstacles", ""), ("rep_r", 3.0),
                              ("k_rep", 1.4), ("tangential", 1.0),
                              ("block_timeout", 20.0), ("fixed_target", "")):
            self.declare_parameter(name, default)
        g = lambda n: self.get_parameter(n).value                     # noqa: E731
        self.fov, self.size = float(g("fov")), int(g("size"))
        self.dt = 1.0 / max(1.0, float(g("control_hz")))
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

        # ---- 避让 ----
        self.avoid = bool(g("avoid"))
        # "n,e,r;n,e,r"：圆柱障碍，n 北 e 东，r 半径（米）
        self.obstacles = self._parse_obstacles(str(g("obstacles")))
        self.rep_r = float(g("rep_r"))              # 从障碍表面起算的斥力影响半径
        self.k_rep = float(g("k_rep"))              # 斥力上限（与引力同量级；太大会只会倒退）
        self.tangential = float(g("tangential"))    # 切向权重：唯一的防局部极小手段
        self.min_clear = 1e9                        # 全程到障碍表面的最小余量
        self.min_clear_at = (0.0, 0.0)
        self.hit = False                            # 是否真的擦进过圆柱
        self.avoid_ticks = 0                        # 斥力生效的控制周期数
        self.side = 0                               # 绕行方向锁：0=未定，+1/-1=已锁定
        self.block_ticks = 0                        # 连续「没有进展」的控制周期数
        self.best_dist = 1e9                        # 到当前目标的历史最近距离
        # 「没有进展」才计时：绕行时距离先变大再变小是正常的，
        # 单纯按"斥力生效了多久"计时会把一次成功的绕行误判成被挡住（实测过）。
        # 目标被障碍整个包住时斥力永远消不掉，会一直绕圈（离线复现过 50 m 的圈），
        # 真机上等于电池耗光，所以给个上限，超时就放弃这个目标。
        self.block_timeout = float(g("block_timeout"))
        # 固定目标：给了就直接飞到这个世界坐标，不吃检测结果。
        # 为什么需要：同一张纹理图、同一套参数，逐帧反算出来的目标位置每轮能差 3–8 m
        # （低空假目标奠基 + 框中心抖动 + 关联重建），拿它验证避让等于在用噪声当基准。
        # 固定目标让「避让开/关」成为唯一变量，轨迹才可复现。
        ft = str(g("fixed_target")).strip()
        self.fixed: tuple[float, float] | None = None
        if ft:
            try:
                a, b = [float(x) for x in ft.split(",")]
                self.fixed = (a, b)
            except ValueError:
                self.get_logger().warn(f"fixed_target 读不懂，已忽略：{ft}")
        self._ftrack: Track | None = None

        # 初始高度必须是 0，不能是 20：第一帧 /uav/pose 到达之前如果默认成 20 m，
        # 就通过 min_alt 门限了，于是拿「假设高度 20 m」去反算实际 1–5 m 高度的画面，
        # 目标坐标直接错 3–10 m，之后靠 match_dist=4 m 的关联永远拉不回来。
        # 实测表现：同一张纹理图每轮反算出的 bus 位置差 3–8 m，看起来像"检测不稳定"，
        # 实际是这一行初始值写错了。
        self.pose = (0.0, 0.0, 0.0)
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
        if self.obstacles:
            ob = "  ".join(f"({n:+.1f},{e:+.1f}) r={r:.1f}" for n, e, r in self.obstacles)
            self.get_logger().info(f"障碍 {len(self.obstacles)} 个：{ob} | "
                                   f"避让={'开' if self.avoid else '关'} R={self.rep_r} m "
                                   f"k={self.k_rep} 切向={self.tangential}")

    def _parse_obstacles(self, spec: str) -> list[tuple[float, float, float]]:
        """把 "n,e,r;n,e,r" 解析成 [(n,e,r)]。写错就跳过并告警，不让节点崩。"""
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
            else:
                self.get_logger().warn(f"障碍参数缺半径，已跳过：{piece}")
        return out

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
        n_c, e_c, h_c = self.pose
        # 还没起飞（或刚起飞）时不要发速度指令：sitl_bridge 在 AUTO.TAKEOFF 阶段
        # 根本不听 cmd_vel，指令只会让"避障生效"的计数空转，最后被 block_timeout 判成
        # "目标被挡住"而放弃——这个坑在固定目标模式下必然踩到，加一道高度门限挡掉。
        if h_c < self.min_alt:
            self.cmd_pub.publish(Twist())
            return
        if self.fixed is not None:
            if self._ftrack is None:
                self._ftrack = Track(self.fixed[0], self.fixed[1], 0, 1.0)
                self._ftrack.hits = self.confirm
                self.get_logger().info(
                    f"固定目标 ({self.fixed[0]:+.2f},{self.fixed[1]:+.2f})，"
                    f"不依赖检测结果（专门用来验证避让）")
            cand = [] if (self.patrol and self._ftrack.visited) else [self._ftrack]
        else:
            cand = [t for t in self.tracks
                    if (not self.want_set or t.name in self.want_set) and t.hits >= self.confirm]
            if self.patrol:
                cand = [t for t in cand if not t.visited]
        if not cand:
            self.cmd_pub.publish(Twist())
            # 巡访结束不要静默停住，明确打一条收工日志，否则看起来像卡死
            if self.patrol and self.n_done > 0 and not self.done_reported:
                self.get_logger().info(f"=== 巡检完成：{self.n_done} 个目标全部到达，悬停待命 ===")
                self._log_avoid_summary()
                self.done_reported = True
            return
        if self.cur is None or self.cur not in cand:
            self.cur = min(cand, key=lambda t: math.hypot(t.n - n_c, t.e - e_c))
            self.best_dist = math.hypot(self.cur.n - n_c, self.cur.e - e_c)
            self.block_ticks = 0
            self.side = 0
            self.get_logger().info(f"目标 #{self.cur.id} {self.cur.name} @ "
                                   f"({self.cur.n:+.1f},{self.cur.e:+.1f}) 距离 "
                                   f"{math.hypot(self.cur.n - n_c, self.cur.e - e_c):.1f} m")

        dn, de = self.cur.n - n_c, self.cur.e - e_c
        dist = math.hypot(dn, de)
        if dist < 1e-6:
            self.cmd_pub.publish(Twist())
            return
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
        gn, ge = dn / dist, de / dist

        # 全程统计贴障余量：不避让时这个数会变成负数，就是事故
        for on, oe, o_r in self.obstacles:
            clear = math.hypot(n_c - on, e_c - oe) - o_r
            if clear < self.min_clear:
                self.min_clear, self.min_clear_at = clear, (n_c, e_c)
            if clear < 0.0 and not self.hit:
                self.hit = True
                self.get_logger().warn(
                    f"!! 侵入障碍 ({on:+.1f},{oe:+.1f}) r={o_r:.1f}，余量 {clear:+.2f} m "
                    f"@ 机位 ({n_c:+.2f},{e_c:+.2f})")

        dn_dir, de_dir = gn, ge
        if self.avoid and self.obstacles:
            push_n = push_e = tan_n = tan_e = 0.0
            active = False
            for on, oe, o_r in self.obstacles:
                vn_, ve_ = n_c - on, e_c - oe
                d = math.hypot(vn_, ve_)
                if d < 1e-6:
                    continue
                surf = d - o_r
                if surf >= self.rep_r:
                    continue
                # 只对"挡在去路上"的障碍施力：背后的不推，否则一起飞就被推回起点
                if (on - n_c) * gn + (oe - e_c) * ge <= 0.0:
                    continue
                k = 1.0 - max(surf, 0.0) / self.rep_r      # 0=影响边界，1=贴脸
                push_n += self.k_rep * k * vn_ / d
                push_e += self.k_rep * k * ve_ / d
                # 切向：正对障碍时引力与斥力精确抵消，没有这个分量就原地卡死。
                # 方向一旦选定就锁住（self.side）。不锁会怎样：绕到侧面后判据翻转，
                # 切向左右摆，实测绕出 50 m 的圈还到不了目标。
                t1n, t1e = -ve_ / d, vn_ / d
                if self.side == 0:
                    self.side = 1 if (t1n * gn + t1e * ge) >= -0.15 else -1
                tan_n += self.tangential * k * self.side * t1n
                tan_e += self.tangential * k * self.side * t1e
                active = True
            if active:
                self.avoid_ticks += 1
                if dist < self.best_dist - 0.25:
                    self.best_dist = dist
                    self.block_ticks = 0
                else:
                    self.block_ticks += 1
                mn, me = gn + push_n + tan_n, ge + push_e + tan_e
                nrm = math.hypot(mn, me)
                if nrm > 1e-6:
                    dn_dir, de_dir = mn / nrm, me / nrm
                    speed *= 0.85                          # 绕行降速，别贴着圆柱高速掠过
                if self.avoid_ticks % 20 == 1:
                    near = min(math.hypot(n_c - o[0], e_c - o[1]) - o[2] for o in self.obstacles)
                    self.get_logger().info(
                        f"避障生效：到障碍表面 {near:+.2f} m，绕行侧 "
                        f"{'右' if self.side > 0 else '左'}，指令方向 "
                        f"({dn_dir:+.2f},{de_dir:+.2f}) 速度 {speed:.2f} m/s")
                if self.block_ticks * self.dt > self.block_timeout:
                    self.get_logger().warn(
                        f"!! 目标 #{self.cur.id} {self.cur.name} 被障碍挡住 "
                        f"{self.block_timeout:.0f} s，放弃并切下一个")
                    self.cur.visited = True
                    self.n_done += 1
                    self.cur = None
                    self.block_ticks = 0
                    self.side = 0
                    self.cmd_pub.publish(Twist())
                    return
            else:
                self.block_ticks = 0
                self.side = 0

        cmd = Twist()
        cmd.linear.x = speed * dn_dir
        cmd.linear.y = speed * de_dir
        self.cmd_pub.publish(cmd)

        pt = PointStamped()
        pt.header.stamp = self.get_clock().now().to_msg()
        pt.header.frame_id = "map"
        pt.point.x, pt.point.y, pt.point.z = self.cur.n, self.cur.e, 0.0
        self.cur_pub.publish(pt)

    def _log_avoid_summary(self) -> None:
        if not self.obstacles:
            return
        st = "撞了" if self.hit else "没进圆柱"
        self.get_logger().info(
            f"=== 避让小结：全程最小余量 {self.min_clear:+.2f} m @ "
            f"({self.min_clear_at[0]:+.2f},{self.min_clear_at[1]:+.2f})，{st}；"
            f"斥力生效 {self.avoid_ticks} 个控制周期 ===")

    def report(self) -> None:
        n_c, e_c, h = self.pose
        clr = ""
        if self.obstacles:
            clr = f" | 贴障余量 {self.min_clear:+.2f} m"
        if not self.tracks:
            self.get_logger().info(f"机位 ({n_c:+.1f},{e_c:+.1f}) h={h:.1f} | 无目标{clr}")
            return
        s = "  ".join(f"#{t.id}{t.name}({t.n:+.1f},{t.e:+.1f}){'✓' if t.visited else ''}"
                      for t in self.tracks)
        self.get_logger().info(f"机位 ({n_c:+.1f},{e_c:+.1f}) h={h:.1f} | "
                               f"{len(self.tracks)} 个目标：{s}{clr}")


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
