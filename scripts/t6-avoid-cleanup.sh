#!/bin/bash
# 清场：停掉所有上一轮的 ROS 节点、rqt 和 SITL，避免它们抢话题。
# 上一轮残留的 visual_servo 会和新的同时发 /uav/cmd_vel，轨迹立刻变成两份指令叠加的结果。
set -u
SELF=$$
pkill -INT -f "ros2 launch uav_sim" 2>/dev/null
sleep 4
for pat in "install/uav_sim/lib" "install/uav_detector/lib" "rqt_image_view"; do
    for p in $(pgrep -f "$pat" 2>/dev/null); do
        [ "$p" = "$SELF" ] && continue
        kill -9 "$p" 2>/dev/null
    done
done
pkill -9 arducopter 2>/dev/null
tmux kill-session -t sitl 2>/dev/null
sleep 1
echo "cleaned; 剩下 ROS 节点进程数：$(pgrep -f 'install/uav_sim/lib' 2>/dev/null | wc -l)"
