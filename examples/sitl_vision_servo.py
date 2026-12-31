#!/usr/bin/env python3
"""SITL 里的视觉伺服闭环：合成俯视画面 → YOLO 检测 → 反算地面坐标 → 速度指令 → 框居中。

这是「检测 → 决策 → 控制」整条链的最小可运行版本，不需要真相机也不需要板子：

    ┌─ 地面纹理（一张 COCO 图当"地面"）─┐
    │  相机在 (n,e,h) 俯视，FOV=60°      │ → 640×640 合成画面
    └────────────────────────────────────┘
                    ↓ YOLO11n（onnxruntime）
              框中心 (px,py)
                    ↓ 反投影
         地面偏移 (dn,de) = ((320-py)·s, (px-320)·s),  s = 2h·tan(FOV/2)/640
                    ↓ SET_POSITION_TARGET_LOCAL_NED（只给速度）
             无人机朝目标飞 → 框回到画面中心 → 收敛

    python sitl_vision_servo.py --onnx ~/Projects/smoke_rknn/yolo11n_640_split.onnx \
        --texture ~/Projects/smoke_rknn/bus.jpg --alt 5 --out /tmp/servo

验收看两件事：`|dn|,|de|` 单调收敛到 <0.4 m，以及最后一张图里框基本居中。
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from pymavlink import mavutil

# ---- 检测器（与仓库其它脚本同一套 ONNX 后处理口径） -------------------------
sys.path.insert(0, str(Path(__file__).resolve().parent))
from detector_core import OnnxBackend  # noqa: E402

TYPE_MASK_VEL = 0b0000111111000111     # 只启用 vx/vy/vz
COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant "
        "stop_sign parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe "
        "backpack umbrella handbag tie suitcase frisbee skis snowboard sports_ball kite bat_glove "
        "skateboard surfboard racket bottle wine_glass cup fork knife spoon bowl banana apple "
        "sandwich orange broccoli carrot hot_dog pizza donut cake chair couch potted_plant bed "
        "dining_table toilet tv laptop mouse remote keyboard cell_phone microwave oven toaster "
        "sink refrigerator book clock vase scissors teddy_bear hair_drier toothbrush").split()
FOV_DEG = 60.0


class GroundCamera:
    """把一张图铺成地面，相机在 (n,e,h) 垂直俯视，切出 640×640 画面。

    世界坐标用 NED：n 向北、e 向东。画面第 0 行 = 最北，第 0 列 = 最西。
    """

    def __init__(self, texture_path: str, ground_w: float = 24.0, size: int = 640, fov: float = FOV_DEG):
        img = cv2.imread(str(texture_path))
        if img is None:
            raise SystemExit(f"读不到纹理图：{texture_path}")
        self.size = size
        self.fov = fov
        self.res = ground_w / img.shape[1]                    # 纹理每像素多少米
        self.tex = img
        self.n1 = img.shape[0] * self.res / 2                 # 纹理最北端的世界 n（行 0 对应最北）
        self.e0 = -img.shape[1] * self.res / 2

    def ground_width(self, h: float) -> float:
        return 2.0 * h * math.tan(math.radians(self.fov / 2))

    def render(self, n: float, e: float, h: float) -> tuple[np.ndarray, float]:
        """返回 (画面, 米/像素)。画面外的地方填灰。"""
        mpp = self.ground_width(h) / self.size               # 每像素米数
        # 行 0 = 最北：n 越大，落在越靠上的行。写成 (n - n0) 会让画面上下颠倒，
        # 于是"目标在画面下方"被算成"目标在南"，无人机会一路朝反方向飞。
        v = (self.n1 - n) / self.res
        u = (e - self.e0) / self.res
        half = self.ground_width(h) / 2 / self.res           # 裁剪半宽（纹理像素）
        x0, y0 = int(round(u - half)), int(round(v - half))
        win = int(round(half * 2))
        out = np.full((win, win, 3), 40, dtype=np.uint8)
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1 = min(self.tex.shape[1], x0 + win)
        sy1 = min(self.tex.shape[0], y0 + win)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = self.tex[sy0:sy1, sx0:sx1]
        return cv2.resize(out, (self.size, self.size), interpolation=cv2.INTER_LINEAR), mpp


def send_vel(m, vn: float, ve: float, vz: float = 0.0) -> None:
    m.mav.set_position_target_local_ned_send(
        0, m.target_system, m.target_component,
        mavutil.mavlink.MAV_FRAME_LOCAL_NED, TYPE_MASK_VEL,
        0, 0, 0, vn, ve, vz, 0, 0, 0, 0, 0)


def drain(m, state: dict) -> int:
    while True:
        msg = m.recv_match(type=["GLOBAL_POSITION_INT", "LOCAL_POSITION_NED", "HEARTBEAT", "STATUSTEXT"],
                           blocking=False)
        if msg is None:
            return 0
        t = msg.get_type()
        if t == "GLOBAL_POSITION_INT":
            state["alt"] = msg.relative_alt / 1000.0
        elif t == "LOCAL_POSITION_NED":
            state["x"], state["y"] = msg.x, msg.y        # 北 / 东，相对起飞点
        elif t == "STATUSTEXT":
            print(f"  飞控: {msg.text}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--conn", default="tcp:127.0.0.1:5760")
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--texture", required=True)
    ap.add_argument("--alt", type=float, default=5.0)
    ap.add_argument("--tolerance", type=float, default=0.4, help="收敛阈值（米）")
    ap.add_argument("--kv", type=float, default=0.8, help="比例系数：v = kv × 偏移(m)")
    ap.add_argument("--vmax", type=float, default=1.5)
    ap.add_argument("--max-steps", type=int, default=120)
    ap.add_argument("--track-cls", default=None, help="只跟这个类（如 bus）；默认锁第一个最大框")
    ap.add_argument("--offset", default="1.8,1.4",
                    help="目标相对起飞点的初始偏移（北,东，米）；设 0,0 则一开始就居中")
    ap.add_argument("--out", default="/tmp/servo")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    cam = GroundCamera(args.texture)
    det = OnnxBackend(args.onnx, conf=0.25, iou=0.45)

    m = mavutil.mavlink_connection(args.conn, source_system=255, source_component=190)
    print(f"连接 {args.conn}")
    if m.wait_heartbeat(timeout=20) is None:
        print("没心跳，SITL 没起")
        return 1
    # 不请求数据流的话 SITL 只按 1 Hz 发 HEARTBEAT，位置一律收不到——
    # 之前"起飞后高度恒为 0"就是这个原因，不是没起飞。
    for sid, rate in ((mavutil.mavlink.MAV_DATA_STREAM_POSITION, 10),
                      (mavutil.mavlink.MAV_DATA_STREAM_EXTENDED_STATUS, 4),
                      (mavutil.mavlink.MAV_DATA_STREAM_EXTRA1, 10)):
        m.mav.request_data_stream_send(m.target_system, m.target_component, sid, rate, 1)

    m.mav.param_set_send(m.target_system, m.target_component, b"ARMING_CHECK", 0.0,
                         mavutil.mavlink.MAV_PARAM_TYPE_INT32)
    time.sleep(0.5)

    # SITL 刚起来时 EKF 还没 ready，此时 arm 会被拒（Accels inconsistent / EKF attitude is bad）。
    # 等它自己报 "is using GPS"，再 arm，失败就退避重试——这比固定 sleep 稳。
    print("等 EKF 收敛 …")
    t0 = time.time()
    while time.time() - t0 < 45:
        msg = m.recv_match(type=["STATUSTEXT", "HEARTBEAT"], blocking=True, timeout=1)
        if msg is None:
            continue
        if msg.get_type() == "STATUSTEXT" and "is using GPS" in msg.text:
            print("  EKF 已用上 GPS")
            break

    m.set_mode("GUIDED")
    time.sleep(1.0)
    armed = False
    for attempt in range(8):
        m.arducopter_arm()
        ack = m.recv_match(type="COMMAND_ACK", blocking=True, timeout=4)
        if ack is not None and ack.command == 400 and ack.result == 0:
            armed = True
            break
        print(f"  解锁被拒（第 {attempt + 1} 次），2 s 后重试")
        time.sleep(2)
    if not armed:
        print("8 次都没解锁成功，看飞控日志")
        return 2

    print(f"起飞到 {args.alt} m")
    state = {"alt": 0.0}
    t0 = time.time()
    while time.time() - t0 < 60:
        # 起飞指令要持续重发：SITL 偶发丢掉第一帧，重发不会有副作用
        if time.time() - t0 < 1.0 or int(time.time() - t0) % 5 == 0:
            m.mav.command_long_send(m.target_system, m.target_component,
                                    mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0, 0, 0, 0, 0, 0, 0, args.alt)
        drain(m, state)
        if state["alt"] >= args.alt - 0.6:
            break
        time.sleep(0.1)
    if state["alt"] < args.alt - 0.6:
        print(f"没到目标高度（当前 {state['alt']:.2f} m），退出")
        return 2
    print(f"到达高度 {state['alt']:.2f} m，开始视觉伺服\n")

    # 世界坐标对齐：地面纹理原点 = SITL 起飞点，相机位置直接取 LOCAL_POSITION_NED（北/东），
    # 这样画面随飞控真实位置变化，才叫闭环；用速度积分去"猜"位置只是自欺欺人。
    state.setdefault("x", 0.0)
    state.setdefault("y", 0.0)
    off_n, off_e = (float(v) for v in args.offset.split(","))
    print(f"{'步':>3} {'框数':>4} {'类别':<10} {'偏移 dn/de(m)':>16} {'速度 vn/ve':>14} {'基准(px,py)':>14} {'机位 n/e':>14}")
    frames = []
    converged = False
    locked_cls, last_c = None, None          # 锁定的目标类别 + 上一帧中心（防跳框）
    track = []                               # 机位轨迹，最后画到纹理上
    for step in range(args.max_steps):
        drain(m, state)
        h = max(1.0, state["alt"])
        img, mpp = cam.render(state["x"] - off_n, state["y"] - off_e, h)
        track.append((state["x"], state["y"]))
        boxes = det.infer(img)
        if not boxes:
            send_vel(m, 0, 0)
            print(f"{step:3d} {0:4d} {'-':<10} {'-':>16} {'-':>14} {'-':>14} "
                  f"{state['x']:+6.2f}/{state['y']:+6.2f}")
            time.sleep(0.05)
            continue

        if locked_cls is None:
            pool = [x for x in boxes if args.track_cls is None or COCO[x.cls] == args.track_cls]
            if not pool:
                send_vel(m, 0, 0)
                continue
            b = max(pool, key=lambda x: (x.x2 - x.x1) * (x.y2 - x.y1))     # 首次：取最大的
            locked_cls = b.cls
            print(f"锁定目标：{COCO[b.cls]} (cls={b.cls})")
        else:
            # 同一目标必须同类且离上一帧中心最近，否则会在 person / bus 之间来回跳
            same = [x for x in boxes if x.cls == locked_cls]
            if not same:
                send_vel(m, 0, 0)
                print(f"{step:3d} 目标丢失（同类框 0 个），悬停等待")
                time.sleep(0.05)
                continue
            b = min(same, key=lambda x: abs((x.x1 + x.x2) / 2 - last_c[0]) + abs((x.y1 + x.y2) / 2 - last_c[1]))
        cx, cy = (b.x1 + b.x2) / 2, (b.y1 + b.y2) / 2
        dn = -(cy - cam.size / 2) * mpp
        de = (cx - cam.size / 2) * mpp
        name = COCO[b.cls] if 0 <= b.cls < len(COCO) else str(b.cls)
        last_c = (cx, cy)
        vn = float(np.clip(args.kv * dn, -args.vmax, args.vmax))
        ve = float(np.clip(args.kv * de, -args.vmax, args.vmax))
        send_vel(m, vn, ve)

        if step % 3 == 0 or (abs(dn) < args.tolerance and abs(de) < args.tolerance):
            print(f"{step:3d} {len(boxes):4d} {name:<10} {dn:+7.2f}/{de:+7.2f} "
                  f"{vn:+6.2f}/{ve:+6.2f} {cx:7.0f},{cy:6.0f} "
                  f"{state['x']:+6.2f}/{state['y']:+6.2f}")
        if step % 3 == 0 or step == 1:
            vis = img.copy()
            for bb in boxes:
                p1 = (int(bb.x1), int(bb.y1))
                p2 = (int(bb.x2), int(bb.y2))
                cv2.rectangle(vis, p1, p2, (0, 200, 255), 2)
                cv2.putText(vis, f"{COCO[bb.cls] if bb.cls < len(COCO) else bb.cls} {bb.score:.2f}",
                            (p1[0], max(12, p1[1] - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 200, 255), 2)
            cv2.drawMarker(vis, (cam.size // 2, cam.size // 2), (0, 255, 0), cv2.MARKER_CROSS, 30, 2)
            cv2.putText(vis, f"step {step}  dn={dn:+.2f} de={de:+.2f} m  h={h:.1f} m", (10, 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
            frames.append(vis)
            cv2.imwrite(str(out / f"step_{step:03d}.png"), vis)

        if abs(dn) < args.tolerance and abs(de) < args.tolerance:
            converged = True
            send_vel(m, 0, 0)
            print(f"\n✓ 第 {step} 步收敛：目标在画面中心 ±{args.tolerance} m 内")
            break
        time.sleep(0.05)

    send_vel(m, 0, 0)
    time.sleep(0.5)
    m.set_mode("LOITER")
    print("切 LOITER（悬停保持）")

    if track:
        tex = cam.tex.copy()
        def w2p(n, e):
            return int((e - cam.e0) / cam.res), int((cam.n1 - n) / cam.res)
        pts = np.array([w2p(n, e) for n, e in track], dtype=np.int32)
        cv2.polylines(tex, [pts], False, (0, 90, 255), 3)
        cv2.circle(tex, w2p(*track[0]), 9, (0, 200, 0), -1)          # 起点
        cv2.circle(tex, w2p(*track[-1]), 9, (0, 0, 255), -1)         # 终点
        cv2.drawMarker(tex, w2p(off_n, off_e), (255, 0, 255), cv2.MARKER_STAR, 26, 3)   # 目标
        cv2.putText(tex, f"start {track[0][0]:+.1f},{track[0][1]:+.1f}  end {track[-1][0]:+.1f},{track[-1][1]:+.1f}",
                    (12, tex.shape[0] - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imwrite(str(out / "servo_track.png"), tex)
        print(f"轨迹图：{out / 'servo_track.png'}（绿=起点 红=终点 星=目标）")

    if frames:
        k = min(4, len(frames))
        pick = [frames[int(i * (len(frames) - 1) / max(1, k - 1))] for i in range(k)]
        strip = np.hstack(pick) if len(pick) > 1 else pick[0]
        cv2.imwrite(str(out / "servo_strip.png"), strip)
        print(f"关键帧拼图：{out / 'servo_strip.png'}")

    return 0 if converged else 4


if __name__ == "__main__":
    sys.exit(main())










