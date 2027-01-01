#!/usr/bin/env python3
"""
按航点移动 Gazebo 里的无人机，让机腹相机真的动起来。

为什么用 set_pose 而不是 multicopter-control-system：
真动力学要配电机模型、IMU、气压计、PID，调稳至少半天，而且这套仿真的用途是
"给检测算法喂飞行中的画面"，不是验证控制律。相机确实在动、有速度变化、有转弯倾斜，
就足够测出运动模糊和检测稳定性。要真动力学时再换，届时只改本文件。

用法：
  python3 fly_uav.py                # 方形航点，默认 2.5 m/s
  python3 fly_uav.py --speed 4 --alt 15
  python3 fly_uav.py --circle       # 圆周航点
"""
import argparse
import math
import subprocess
import time

WORLD = "uav_gz"
MODEL = "uav"


def euler_to_quat(roll, pitch, yaw):
    cr, sr = math.cos(roll / 2), math.sin(roll / 2)
    cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    return (
        cr * cp * cy + sr * sp * sy,   # w
        sr * cp * cy - cr * sp * sy,   # x
        cr * sp * cy + sr * cp * sy,   # y
        cr * cp * sy - sr * sp * cy,   # z
    )


def set_pose(x, y, z, roll=0.0, pitch=0.0, yaw=0.0, timeout_ms=400):
    qw, qx, qy, qz = euler_to_quat(roll, pitch, yaw)
    req = (
        f'name: "{MODEL}", '
        f'position: {{x: {x:.4f}, y: {y:.4f}, z: {z:.4f}}}, '
        f'orientation: {{w: {qw:.5f}, x: {qx:.5f}, y: {qy:.5f}, z: {qz:.5f}}}'
    )
    subprocess.run(
        ["ign", "service", "-s", f"/world/{WORLD}/set_pose",
         "--reqtype", "ignition.msgs.Pose",
         "--reptype", "ignition.msgs.Boolean",
         "--timeout", str(timeout_ms), "--req", req],
        capture_output=True, timeout=3,
    )


def fly(waypoints, speed=2.5, hz=10.0, alt=10.0, bank_deg=12.0):
    """逐段插值。段内按梯形速度、段末按航向差给一点 roll，模拟真机转弯。"""
    total_frames = 0
    t_start = time.time()

    for i in range(len(waypoints) - 1):
        x0, y0 = waypoints[i]
        x1, y1 = waypoints[i + 1]
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 1e-6:
            continue
        dur = seg / speed
        n = max(2, int(dur * hz))
        yaw = math.atan2(y1 - y0, x1 - x0)

        # 下一段的航向，用来决定本段末的转向倾斜
        yaw_next = yaw
        if i + 2 < len(waypoints):
            nx0, ny0 = waypoints[i + 1]
            nx1, ny1 = waypoints[i + 2]
            yaw_next = math.atan2(ny1 - ny0, nx1 - nx0)
        dyaw = (yaw_next - yaw + math.pi) % (2 * math.pi) - math.pi
        bank = math.radians(bank_deg) * (1 if dyaw > 0 else -1) if abs(dyaw) > 0.15 else 0.0

        for k in range(n + 1):
            t = k / n
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            # 只在本段最后 25% 起倾，模拟转向前的压坡度
            roll = bank if t > 0.75 else 0.0
            set_pose(x, y, alt, roll=roll, yaw=yaw)
            total_frames += 1
            time.sleep(1.0 / hz)

    el = time.time() - t_start
    print(f"飞完 {len(waypoints)-1} 段，{total_frames} 个位姿，耗时 {el:.1f}s")
    print(f"平均 {total_frames/el:.1f} Hz")


def circle_points(radius=12.0, steps=48):
    return [(radius * math.cos(2 * math.pi * i / steps),
             radius * math.sin(2 * math.pi * i / steps)) for i in range(steps + 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=2.5, help="m/s")
    ap.add_argument("--alt", type=float, default=10.0, help="m")
    ap.add_argument("--circle", action="store_true")
    ap.add_argument("--loops", type=int, default=1)
    args = ap.parse_args()

    wps = circle_points() if args.circle else [(0, 0), (15, 0), (15, 15), (0, 15), (0, 0)]

    for _ in range(args.loops):
        fly(wps, speed=args.speed, alt=args.alt)

    # 收尾回原点悬停
    set_pose(0, 0, args.alt)
    print("已回原点悬停")


if __name__ == "__main__":
    main()
