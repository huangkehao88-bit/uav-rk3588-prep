#!/bin/bash
# 一键：Gazebo 仿真 + 相机桥接 + YOLO 检测 + rqt 看图
# 用法：bash wsl_run_demo.sh
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
export DISPLAY=${DISPLAY:-:0}
source /opt/ros/humble/setup.bash
WS=/mnt/d/Projects/uav-rk3588-prep/ros2_ws
cd "$WS"
source install/setup.bash

LOG=/tmp/demo
mkdir -p "$LOG"

echo "=== 1. 清理旧进程 ==="
pkill -9 -f "ign gazebo" 2>/dev/null
pkill -9 -f "detector_node" 2>/dev/null
pkill -9 -f "rqt_image_view" 2>/dev/null
pkill -9 -f "parameter_bridge" 2>/dev/null
sleep 2

echo "=== 2. 起 Gazebo ==="
WORLD=$WS/src/uav_sim/worlds/gz_uav_demo.sdf
ls -lh "$WORLD"
nohup ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 "$WORLD" > "$LOG/gz.log" 2>&1 &
echo "gz pid=$!"
sleep 12
pgrep -f "ign gazebo" > /dev/null && echo "Gazebo 起来了" || (echo "Gazebo 失败"; tail -20 "$LOG/gz.log")

echo ""
echo "=== 3. 相机桥接 ==="
nohup ros2 run ros_gz_bridge parameter_bridge \
  /camera/image_raw@sensor_msgs/msg/Image[ignition.msgs.Image \
  /camera/camera_info@sensor_msgs/msg/CameraInfo[ignition.msgs.CameraInfo \
  > "$LOG/bridge.log" 2>&1 &
echo "bridge pid=$!"
sleep 5

echo ""
echo "=== 4. 检测节点（ONNX CPU）==="
nohup ros2 launch uav_detector detect.launch.py \
  model_path:=/mnt/d/Projects/uav-rk3588-prep/yolo11n.onnx \
  backend:=onnx \
  annotate_topic:=/detections/image \
  > "$LOG/det.log" 2>&1 &
echo "detector pid=$!"
sleep 10
tail -12 "$LOG/det.log"

echo ""
echo "=== 5. 话题检查 ==="
ros2 topic list 2>/dev/null | grep -E "camera|detection"
echo "--- /camera/image_raw 频率 ---"
timeout 5 ros2 topic hz /camera/image_raw 2>&1 | head -3
echo "--- /detections 频率 ---"
timeout 5 ros2 topic hz /detections 2>&1 | head -3