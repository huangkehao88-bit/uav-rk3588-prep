#!/bin/bash
# 删 VM 前的最终验证：用从 VM 取出来的 yolo11n_640.onnx 在 WSL2 跑完整链路
# 目的：确认「老环境跑出的模型 + 新环境」完全兼容，VM 可以安全删掉
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
export DISPLAY=${DISPLAY:-:0}
source /opt/ros/humble/setup.bash
WS=/mnt/d/Projects/uav-rk3588-prep/ros2_ws
cd "$WS"
source install/setup.bash

MODEL=/mnt/d/Projects/uav-rk3588-prep/models/smoke_rknn_full/yolo11n_640.onnx
LOG=/tmp/demo_vm
mkdir -p "$LOG"

echo "=== 0. 用的是哪个模型 ==="
ls -lh "$MODEL"
md5sum "$MODEL"

echo ""
echo "=== 1. 清理旧进程 ==="
pkill -9 -f "ign gazebo" 2>/dev/null
pkill -9 -f "detector_node" 2>/dev/null
pkill -9 -f "rqt_image_view" 2>/dev/null
pkill -9 -f "parameter_bridge" 2>/dev/null
sleep 2

echo ""
echo "=== 2. 起 Gazebo ==="
WORLD=$WS/src/uav_sim/worlds/gz_uav_demo.sdf
nohup ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 "$WORLD" > "$LOG/gz.log" 2>&1 &
echo "gz pid=$!"
sleep 14
if pgrep -f "ign gazebo" > /dev/null; then echo "✓ Gazebo 启动成功"; else echo "✗ Gazebo 失败"; tail -20 "$LOG/gz.log"; fi

echo ""
echo "=== 3. 相机桥接（话题 /camera）==="
nohup ros2 run ros_gz_bridge parameter_bridge \
  /camera@sensor_msgs/msg/Image[ignition.msgs.Image \
  > "$LOG/bridge.log" 2>&1 &
echo "bridge pid=$!"
sleep 5

echo ""
echo "=== 4. 检测节点（VM 模型）==="
nohup ros2 launch uav_detector detect.launch.py \
  model_path:=$MODEL \
  backend:=onnx \
  image_topic:=/camera \
  annotate_topic:=/detections/image \
  > "$LOG/det.log" 2>&1 &
echo "detector pid=$!"
sleep 12
echo "--- detector 日志尾部 ---"
tail -14 "$LOG/det.log"

echo ""
echo "=== 5. 话题与频率 ==="
ros2 topic list 2>/dev/null | grep -E "camera|detection"
echo "--- /camera 频率 ---"
timeout 6 ros2 topic hz /camera 2>&1 | head -3
echo "--- /detections 频率 ---"
timeout 6 ros2 topic hz /detections 2>&1 | head -3

echo ""
echo "=== 6. 开 rqt 看图 ==="
export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000
nohup ros2 run rqt_image_view rqt_image_view /detections/image > "$LOG/rqt.log" 2>&1 &
echo "rqt pid=$!"
sleep 8
if pgrep -f rqt_image_view > /dev/null; then
  echo "✓ rqt_image_view 已打开"
else
  echo "✗ rqt 打开失败，日志："
  tail -20 "$LOG/rqt.log"
fi

echo ""
echo "=== 完成，窗口应已在 Windows 桌面可见 ==="
