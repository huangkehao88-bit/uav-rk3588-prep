#!/usr/bin/env python3
"""SITL 控制链路自检：切 GUIDED → 解锁 → 起飞到 5 m → 悬停 → 报告位置。

这是「检测喂给飞控」之前的必经一步：先证明我们能控制它，再去谈感知。

    python sitl_fly.py --alt 5
    python sitl_fly.py --land          # 顺手降落
"""
from __future__ import annotations

import argparse
import math
import sys
import time

from pymavlink import mavutil

ACCEPT = 0


def log(s: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {s}", flush=True)


def wait_state(m, pred, what: str, timeout: float = 12.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        msg = m.recv_match(type=["HEARTBEAT", "GLOBAL_POSITION_INT", "STATUSTEXT", "COMMAND_ACK"],
                           blocking=True, timeout=1)
        if msg is None:
            continue
        if msg.get_type() == "STATUSTEXT":
            log(f"  飞控: {msg.text}")
        elif msg.get_type() == "COMMAND_ACK" and msg.command in (400, 21, 22, 176):
            log(f"  ACK cmd={msg.command} result={msg.result}")
        elif pred(msg):
            log(f"  ✓ {what}")
            return True
    log(f"  ✗ 超时未达成：{what}")
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--conn", default="tcp:127.0.0.1:5760")
    ap.add_argument("--alt", type=float, default=5.0)
    ap.add_argument("--land", action="store_true")
    args = ap.parse_args()

    m = mavutil.mavlink_connection(args.conn, source_system=255, source_component=190)
    log(f"连接 {args.conn}")
    if m.wait_heartbeat(timeout=20) is None:
        log("没心跳，SITL 没起")
        return 1

    log("关掉解锁前检查（SITL 里没必要等 GPS/罗盘收敛）")
    m.mav.param_set_send(m.target_system, m.target_component, b"ARMING_CHECK", 0.0,
                         mavutil.mavlink.MAV_PARAM_TYPE_INT32)
    time.sleep(0.5)

    log("切 GUIDED")
    m.set_mode("GUIDED")
    wait_state(m, lambda x: x.get_type() == "HEARTBEAT" and x.custom_mode == 4, "进入 GUIDED")

    log("解锁")
    m.arducopter_arm()
    wait_state(m, lambda x: x.get_type() == "HEARTBEAT"
               and (x.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED), "已解锁", timeout=15)

    log(f"起飞到 {args.alt} m")
    m.mav.command_long_send(m.target_system, m.target_component,
                            mavutil.mavlink.MAV_CMD_NAV_TAKEOFF, 0,
                            0, 0, 0, 0, 0, 0, args.alt)
    ok = wait_state(m, lambda x: x.get_type() == "GLOBAL_POSITION_INT"
                    and x.relative_alt / 1000.0 >= args.alt - 0.6, f"高度 {args.alt} m", timeout=25)

    log("悬停 6 s，采样位置")
    print(f"\n{'t(s)':>5} {'高度(m)':>8} {'北(m)':>7} {'东(m)':>7} {'地速(m/s)':>10}")
    t0 = time.time()
    while time.time() - t0 < 6:
        msg = m.recv_match(type="GLOBAL_POSITION_INT", blocking=True, timeout=2)
        if msg is None:
            continue
        log_alt = msg.relative_alt / 1000.0
        v = math.hypot(msg.vx, msg.vy) / 100.0
        print(f"{time.time() - t0:5.1f} {log_alt:8.2f} {msg.lat % 100:7.2f} {msg.lon % 100:7.2f} {v:10.2f}")

    if args.land:
        log("降落")
        m.set_mode("LAND")
        wait_state(m, lambda x: x.get_type() == "GLOBAL_POSITION_INT"
                   and x.relative_alt < 300, "已落地（<0.3 m）", timeout=40)

    log("控制链路 OK" if ok else "起飞没到目标高度，看上面的飞控日志")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
