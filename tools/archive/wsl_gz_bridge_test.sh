#!/bin/bash
# Gazebo 相机 → ROS2 桥接测试
set +e
source /opt/ros/humble/setup.bash

echo "===== gz 当前话题 ====="
ign topic -l 2>/dev/null | head -20

echo ""
echo "===== 启动 bridge（/camera）====="
pkill -f "parameter_bridge" 2>/dev/null
sleep 1
nohup ros2 run ros_gz_bridge parameter_bridge "/camera@sensor_msgs/msg/Image@ignition.msgs.Image" > /tmp/bridge.log 2>&1 &
sleep 6
echo "--- bridge 日志 ---"
tail -8 /tmp/bridge.log

echo ""
echo "===== ROS2 侧话题 ====="
ros2 topic list 2>/dev/null | grep -i camera

echo ""
echo "===== 测 /camera 频率（12 秒）====="
timeout 12 ros2 topic hz /camera 2>&1 | head -6

echo ""
echo "===== 取一帧的头部信息 ====="
timeout 10 ros2 topic echo /camera --once 2>/dev/null | head -12
