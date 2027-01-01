#!/bin/bash
# 步骤 8 第三段：把 Gazebo 的相机直接喂给 uav_detector，验证"3D 仿真 → 检测节点"这段能不能通
# 注意：场景里是纯色几何体，COCO 预训练模型本来就认不出来，这里要验的是链路（编码/QoS/话题），
# 不是精度。有检出更好，没检出不算失败。
export DISPLAY=:0
source /opt/ros/humble/setup.bash
cd /home/hkh/uav-rk3588-prep/ros2_ws || exit 1

echo "=== colcon build（改了 core.py 必须重编，否则 install 里还是旧的）==="
colcon build --packages-select uav_detector 2>&1 | tail -3
source install/setup.bash

gnome-terminal --title=Det-on-gz --geometry=110x12 -- bash -c \
  "source /home/hkh/uav-rk3588-prep/ros2_ws/install/setup.bash; ros2 run uav_detector detector_node --ros-args -p model_path:=/home/hkh/Projects/smoke_rknn/yolo11n_640_split.onnx -p backend:=onnx -p image_topic:=/camera -p conf:=0.2 2>&1 | tee /tmp/det_gz.log; sleep 900" \
  >/dev/null 2>&1 &
sleep 22

echo "=== detector 日志 ==="
grep -viE "ros_gz" /tmp/det_gz.log 2>/dev/null | head -12
echo "=== /detections/image 频率 ==="
timeout 10 ros2 topic hz /detections/image 2>&1 | grep -E "average rate|no new" | head -2
echo "=== /detections 消息条数（5 秒内）==="
timeout 6 ros2 topic echo /detections --once 2>/dev/null | head -5
