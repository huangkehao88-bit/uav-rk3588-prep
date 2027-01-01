#!/bin/bash
# 步骤 8：Gazebo 里搭一台带向下相机的无人机，验证"3D 渲染出的图像能不能进 ROS2"
# 分两段跑：本脚本只起世界 + 检查 gz 侧话题；桥接和看图在 t8-gz-bridge.sh 里
export DISPLAY=:0
source /opt/ros/humble/setup.bash

# 关掉上一轮的 shapes 世界（按 world 文件名精确匹配，不会误杀本脚本：
# 本脚本命令行是 "bash /tmp/t8-gz-world.sh"，不含 shapes.sdf）
pkill -f "shapes.sdf" 2>/dev/null
sleep 2

WORLD=/home/hkh/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
test -f "$WORLD" || { echo "!! 没找到 $WORLD"; exit 1; }

gnome-terminal --title=GZ-world --geometry=110x12 -- bash -c \
  "LIBGL_ALWAYS_SOFTWARE=1 ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 -v 3 $WORLD > /tmp/gz_world.log 2>&1; sleep 900" \
  >/dev/null 2>&1 &

echo "等 35 s 让世界加载 + shader 编译..."
sleep 35

echo "=== gz 侧相机话题 ==="
ign topic -l 2>/dev/null | grep -iE "camera|image" | head -6
echo "=== 报错 ==="
grep -iE "\[Err\]|error|fail" /tmp/gz_world.log 2>/dev/null | head -5
echo "=== 实时率 ==="
grep -iE "real.?time|iterations" /tmp/gz_world.log 2>/dev/null | tail -2
