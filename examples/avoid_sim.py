#!/usr/bin/env python3
"""避让控制律的离线数值验证：不起 SITL、不起 ROS，几秒钟跑完，用来先把参数调对。

用法：
    python3 examples/avoid_sim.py
    python3 examples/avoid_sim.py --target 0.9,-4.24 --obstacle 0.5,-3.0,1.6 --out docs/assets

产出：
    avoid_compare.png    不避让 vs 避让 两条轨迹叠在障碍上
    avoid_metrics.json   两条轨迹的贴障余量、路径长度、是否到达

为什么要有这个脚本：SITL 一轮要三四分钟（起飞 20 m + 逐个飞完目标），
而参数写错时最常见的失败是「正好停在障碍前 1 m 不动」——引力与斥力抵消，
飞机不报错、不报警，就是不走，这种失败在长日志里极难看出来。
先在离线模型上把参数扫一遍，SITL 只做最终验证。

注意：下面的控制律是 `uav_sim/visual_servo.py` 里 `tick()` 的逐行复刻。
改一处必须改两处，否则离线调出来的参数在仿真里对不上。
"""
from __future__ import annotations

import argparse
import json
import math
import os

import cv2
import numpy as np


def run(target, obstacles, avoid, rep_r=3.0, k_rep=1.4, tangential=1.0,
        kv=0.7, vmax=2.5, tol=0.8, dt=0.1, max_steps=800, start=(0.0, 0.0),
        block_timeout=12.0):
    p = (float(start[0]), float(start[1]))
    traj = [p]
    min_clear = 1e9
    min_clear_at = p
    side = 0
    block_ticks = 0
    stopped = "steps"
    for _ in range(max_steps):
        dn, de = target[0] - p[0], target[1] - p[1]
        dist = math.hypot(dn, de)
        if dist < tol:
            stopped = "reached"
            break
        speed = min(vmax, kv * dist) if dist > 2.0 else min(vmax, 0.55 * dist)
        gn, ge = dn / dist, de / dist
        dn_dir, de_dir = gn, ge
        if avoid and obstacles:
            push_n = push_e = tan_n = tan_e = 0.0
            active = False
            for on, oe, o_r in obstacles:
                vn_, ve_ = p[0] - on, p[1] - oe
                d = math.hypot(vn_, ve_)
                if d < 1e-6:
                    continue
                surf = d - o_r
                if surf >= rep_r:
                    continue
                if (on - p[0]) * gn + (oe - p[1]) * ge <= 0.0:
                    continue
                k = 1.0 - max(surf, 0.0) / rep_r
                push_n += k_rep * k * vn_ / d
                push_e += k_rep * k * ve_ / d
                t1n, t1e = -ve_ / d, vn_ / d
                if side == 0:
                    side = 1 if (t1n * gn + t1e * ge) >= -0.15 else -1
                tan_n += tangential * k * side * t1n
                tan_e += tangential * k * side * t1e
                active = True
            if active:
                block_ticks += 1
                mn, me = gn + push_n + tan_n, ge + push_e + tan_e
                nrm = math.hypot(mn, me)
                if nrm > 1e-6:
                    dn_dir, de_dir = mn / nrm, me / nrm
                    speed *= 0.85
                if block_ticks * dt > block_timeout:
                    stopped = "blocked"
                    break
            else:
                block_ticks = 0
                side = 0
        p = (p[0] + speed * dn_dir * dt, p[1] + speed * de_dir * dt)
        traj.append(p)
        for on, oe, o_r in obstacles:
            clear = math.hypot(p[0] - on, p[1] - oe) - o_r
            if clear < min_clear:
                min_clear, min_clear_at = clear, p

    path_len = sum(math.hypot(traj[i][0] - traj[i - 1][0], traj[i][1] - traj[i - 1][1])
                   for i in range(1, len(traj)))
    straight = math.hypot(target[0] - start[0], target[1] - start[1])
    return {
        "avoid": avoid,
        "traj": traj,
        "reached": stopped == "reached",
        "stopped": stopped,
        "end": [round(p[0], 3), round(p[1], 3)],
        "min_clear_m": round(min_clear, 3) if obstacles else None,
        "min_clear_at": [round(min_clear_at[0], 3), round(min_clear_at[1], 3)] if obstacles else None,
        "hit_obstacle": bool(obstacles and min_clear < 0.0),
        "path_len_m": round(path_len, 3),
        "straight_m": round(straight, 3),
        "extra_ratio": round(path_len / straight, 3) if straight > 0 else None,
        "steps": len(traj) - 1,
        "sim_s": round((len(traj) - 1) * dt, 1),
    }


def draw(scene, out_png, span=6.0, px=760):
    target, obstacles = scene["target"], scene["obstacles"]
    img = np.full((px, px, 3), 248, dtype=np.uint8)
    scale = px / (2 * span)

    def w2p(n, e):
        return int(px / 2 + e * scale), int(px / 2 - n * scale)

    for gv in range(-6, 7, 2):
        cv2.line(img, (0, w2p(0, gv - span)[1]), (px, w2p(0, gv - span)[1]),
                 (228, 228, 228), 1)
        cv2.line(img, (w2p(gv, 0)[0], 0), (w2p(gv, 0)[0], px), (228, 228, 228), 1)
    cv2.line(img, (0, px // 2), (px, px // 2), (200, 200, 200), 1)
    cv2.line(img, (px // 2, 0), (px // 2, px), (200, 200, 200), 1)

    for on, oe, o_r in obstacles:
        c = w2p(on, oe)
        r = max(3, int(o_r * scale))
        cv2.circle(img, c, r, (140, 140, 140), -1)
        cv2.circle(img, c, r, (70, 70, 70), 2)
        cv2.putText(img, f"obstacle r={o_r:.1f} m", (c[0] - r, c[1] - r - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60, 60, 60), 2)

    tc = w2p(*target)
    cv2.drawMarker(img, tc, (200, 0, 200), cv2.MARKER_STAR, 26, 3)
    cv2.putText(img, f"target ({target[0]:+.1f},{target[1]:+.1f})",
                (tc[0] + 14, tc[1] + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (160, 0, 160), 2)

    colors = {True: (40, 150, 40), False: (40, 40, 210)}
    labels = {True: "avoid=on ", False: "avoid=off"}
    for res in scene["runs"]:
        pts = np.array([w2p(*t) for t in res["traj"]], dtype=np.int32)
        if len(pts) > 1:
            cv2.polylines(img, [pts], False, colors[res["avoid"]], 3)
        cv2.circle(img, w2p(*res["traj"][-1]), 7, colors[res["avoid"]], -1)
        if res["min_clear_at"]:
            cv2.drawMarker(img, w2p(*res["min_clear_at"]), colors[res["avoid"]],
                           cv2.MARKER_TILTED_CROSS, 18, 2)

    sc = w2p(0.0, 0.0)
    cv2.circle(img, sc, 8, (0, 150, 0), -1)
    cv2.putText(img, "start", (sc[0] + 12, sc[1] + 4), cv2.FONT_HERSHEY_SIMPLEX,
                0.6, (0, 110, 0), 2)

    y = 26
    cv2.putText(img, "Avoidance law, offline check (same code as visual_servo.tick)",
                (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (50, 50, 50), 2)
    y += 30
    for res in scene["runs"]:
        status = "reached" if res["reached"] else f"gave up ({res['stopped']})"
        txt = (f"{labels[res['avoid']]}: clear {res['min_clear_m']:+.2f} m | "
               f"path {res['path_len_m']:.2f} m ({res['extra_ratio']:.2f}x) | {status}")
        cv2.putText(img, txt, (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    colors[res["avoid"]], 2)
        y += 24
    cv2.putText(img, "x = closest approach   lines = flown path",
                (14, px - 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (110, 110, 110), 1)

    os.makedirs(os.path.dirname(out_png) or ".", exist_ok=True)
    cv2.imwrite(out_png, img)
    return out_png


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="0.9,-4.24", help="目标地面坐标 n,e")
    ap.add_argument("--obstacle", default="0.4,-2.0,1.2", help="障碍 n,e,r（可用 ; 分隔多个）")
    ap.add_argument("--rep_r", type=float, default=3.0)
    ap.add_argument("--k_rep", type=float, default=1.4)
    ap.add_argument("--tangential", type=float, default=1.0)
    ap.add_argument("--block_timeout", type=float, default=12.0)
    ap.add_argument("--out", default="docs/assets")
    a = ap.parse_args()

    target = tuple(float(x) for x in a.target.split(","))
    obstacles = [tuple(float(x) for x in p.split(","))
                 for p in a.obstacle.split(";") if p.strip()]

    runs = [run(target, obstacles, avoid=avoid, rep_r=a.rep_r, k_rep=a.k_rep,
                tangential=a.tangential, block_timeout=a.block_timeout)
            for avoid in (False, True)]
    scene = {"target": target, "obstacles": obstacles, "runs": runs,
             "params": {"rep_r": a.rep_r, "k_rep": a.k_rep,
                        "tangential": a.tangential, "block_timeout": a.block_timeout}}

    png = draw(scene, os.path.join(a.out, "avoid_compare.png"))
    metrics = {k: v for k, v in scene.items() if k != "runs"}
    metrics["runs"] = [{k: v for k, v in r.items() if k != "traj"} for r in runs]
    with open(os.path.join(a.out, "avoid_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    print(f"障碍 {obstacles}  目标 {target}")
    for r in runs:
        print(f"  avoid={'on ' if r['avoid'] else 'off'}  "
              f"min_clear={r['min_clear_m']:+.2f} m  "
              f"path={r['path_len_m']:.2f} m ({r['extra_ratio']:.2f}x)  "
              f"{'到达' if r['reached'] else '未到达'}  "
              f"{'撞了' if r['hit_obstacle'] else '没进圆柱'}  {r['sim_s']:.0f} s")
    print(f"图：{png}")


if __name__ == "__main__":
    main()
