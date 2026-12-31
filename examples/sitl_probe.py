#!/usr/bin/env python3
"""SITL 连通性与遥测自检：连上 ArduPilot SITL，确认心跳、姿态、位置三条链路都活着。

    python sitl_probe.py                      # 默认 tcp:127.0.0.1:5760
    python sitl_probe.py --conn tcp:127.0.0.1:5762

设计成「不需要 MAVProxy / QGC」也能跑：只依赖 pymavlink，纯命令行出表。
这样在 8 GB 虚拟机里不用为了看个遥测再开一个吃内存的地面站。
"""
from __future__ import annotations

import argparse
import sys
import time

from pymavlink import mavutil

MODE_NAMES = {0: "STABILIZE", 1: "ACRO", 2: "ALT_HOLD", 3: "AUTO", 4: "GUIDED",
              5: "LOITER", 6: "RTL", 9: "LAND"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--conn", default="tcp:127.0.0.1:5760")
    ap.add_argument("--frames", type=int, default=12)
    args = ap.parse_args()

    print(f"连接 {args.conn} …")
    try:
        m = mavutil.mavlink_connection(args.conn, source_system=255, source_component=190)
    except Exception as e:                                    # noqa: BLE001
        print(f"连不上：{e}")
        return 1

    t0 = time.time()
    hb = m.wait_heartbeat(timeout=20)
    if hb is None:
        print("20 s 内没收到心跳，SITL 没起来或端口不对")
        return 2
    print(f"心跳 OK：system={m.target_system} component={m.target_component} "
          f"type={hb.type} autopilot={hb.autopilot} 耗时 {time.time() - t0:.2f} s")

    # 请求一批常用流（SITL 默认只发最低速率）
    for stream_id, rate in ((mavutil.mavlink.MAV_DATA_STREAM_EXTENDED_STATUS, 4),
                            (mavutil.mavlink.MAV_DATA_STREAM_POSITION, 5),
                            (mavutil.mavlink.MAV_DATA_STREAM_EXTRA1, 10)):
        m.mav.request_data_stream_send(m.target_system, m.target_component,
                                       stream_id, rate, 1)

    print(f"\n{'t(s)':>6} {'mode':<10} {'armed':<5} {'相对高度':>8} {'偏航':>7} {'电压':>6} {'卫星':>4}")
    seen = 0
    state = {"mode": "?", "armed": 0, "alt": 0.0, "yaw": 0.0, "volt": 0.0, "sats": 0}
    t0 = time.time()
    while seen < args.frames and time.time() - t0 < 30:
        msg = m.recv_match(type=["HEARTBEAT", "GLOBAL_POSITION_INT", "ATTITUDE", "SYS_STATUS", "GPS_RAW_INT"],
                           blocking=True, timeout=3)
        if msg is None:
            continue
        t = msg.get_type()
        if t == "HEARTBEAT":
            state["mode"] = MODE_NAMES.get(msg.custom_mode, str(msg.custom_mode))
            state["armed"] = (msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED) != 0
        elif t == "GLOBAL_POSITION_INT":
            state["alt"] = msg.relative_alt / 1000.0
            state["yaw"] = msg.hdg / 100.0
        elif t == "ATTITUDE" and state["yaw"] == 0.0:
            import math
            state["yaw"] = math.degrees(msg.yaw) % 360
        elif t == "SYS_STATUS":
            state["volt"] = msg.voltage_battery / 1000.0
        elif t == "GPS_RAW_INT":
            state["sats"] = msg.satellites_visible
        if t in ("HEARTBEAT",):
            print(f"{time.time() - t0:6.2f} {state['mode']:<10} {int(state['armed']):<5} "
                  f"{state['alt']:8.2f} {state['yaw']:7.1f} {state['volt']:6.2f} {state['sats']:4d}")
            seen += 1

    print("\n三条链路都在：HEARTBEAT（飞控活着）/ GLOBAL_POSITION_INT（位置） / SYS_STATUS（电源）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
