#!/bin/bash
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
source /opt/ros/humble/setup.bash
WS=/mnt/d/Projects/uav-rk3588-prep/ros2_ws
cd "$WS" && source install/setup.bash

echo "=== 1. 重启桥接（/camera -> ROS Image）==="
pkill -9 -f "parameter_bridge" 2>/dev/null
pkill -9 -f "detector_node" 2>/dev/null
sleep 2
nohup ros2 run ros_gz_bridge parameter_bridge \
  /camera@sensor_msgs/msg/Image[ignition.msgs.Image \
  /camera_info@sensor_msgs/msg/CameraInfo[ignition.msgs.CameraInfo \
  > /tmp/demo/bridge2.log 2>&1 &
sleep 5
tail -4 /tmp/demo/bridge2.log

echo ""
echo "=== 2. 用 python 测 /camera 有没有数据 ==="
timeout 15 python3 -c "
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image
rclpy.init()
n = rclpy.create_node('probe')
cnt = {'n': 0, 'shape': None}
def cb(m):
    cnt['n'] += 1
    cnt['shape'] = (m.height, m.width, m.encoding)
n.create_subscription(Image, '/camera', cb, 10)
import time
t0 = time.time()
while time.time() - t0 < 8:
    rclpy.spin_once(n, timeout_sec=0.1)
print('收到帧数:', cnt['n'], '尺寸:', cnt['shape'])
n.destroy_node(); rclpy.shutdown()
" 2>&1 | tail -4

echo ""
echo "=== 3. 重启检测（image_topic:=/camera）==="
nohup ros2 launch uav_detector detect.launch.py \
  model_path:=/mnt/d/Projects/uav-rk3588-prep/yolo11n.onnx \
  backend:=onnx \
  image_topic:=/camera \
  annotate_topic:=/detections/image \
  > /tmp/demo/det2.log 2>&1 &
sleep 12
tail -14 /tmp/demo/det2.log