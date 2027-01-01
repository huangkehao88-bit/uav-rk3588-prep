#!/bin/bash
# 在 WSL2 里启动 Gazebo Fortress，用仓库里同一个世界文件（和 VM 上完全一致的条件）
set +e
source /opt/ros/humble/setup.bash
echo "===== ign gazebo 版本 ====="
ign gazebo --versions 2>&1 | head -4

WORLD=/mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
echo "===== 世界文件 ====="
ls -l "$WORLD"

echo "===== 启动（后台，双引擎 ogre2）====="
pkill -f "ign-gazebo" 2>/dev/null
sleep 1
nohup ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 "$WORLD" > /tmp/gz_wsl.log 2>&1 &
echo "启动 PID $!"
sleep 22

echo "===== 进程状态 ====="
pgrep -a "ign-gazebo" | head -5 || echo "没有 ign-gazebo 进程"
echo "===== 日志前 30 行 ====="
head -30 /tmp/gz_wsl.log
echo "===== 日志里的错误 ====="
grep -iE "error|fail|cannot|unable|no display" /tmp/gz_wsl.log | head -10 || echo "无错误关键字"
