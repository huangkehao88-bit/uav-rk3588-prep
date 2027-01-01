#!/bin/bash
# 步骤 8 第二段：gz 的 /camera 桥进 ROS2，再用 rqt_image_view 看真渲染出来的画面
export DISPLAY=:0
source /opt/ros/humble/setup.bash

# 桥接：ros_topic@ros_type@gz_type，gz 侧同名 /camera
gnome-terminal --title=GZ-bridge --geometry=100x10 -- bash -c \
  "source /opt/ros/humble/setup.bash; ros2 run ros_gz_bridge parameter_bridge /camera@sensor_msgs/msg/Image@ignition.msgs.Image 2>&1 | tee /tmp/bridge.log; sleep 900" \
  >/dev/null 2>&1 &
sleep 10

echo "=== ROS 侧话题 ==="
timeout 6 ros2 topic list 2>/dev/null | grep -i camera
echo "=== /camera 帧率 ==="
timeout 10 ros2 topic hz /camera 2>&1 | grep -E "average rate|no new" | head -3
echo "=== 单帧分辨率 ==="
timeout 8 ros2 topic echo /camera --once --field width 2>/dev/null | head -1
timeout 8 ros2 topic echo /camera --once --field height 2>/dev/null | head -1
echo "=== bridge 日志 ==="
head -5 /tmp/bridge.log 2>/dev/null
