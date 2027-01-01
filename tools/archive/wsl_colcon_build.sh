#!/bin/bash
echo "=== 1. 装 onnxruntime ==="
pip3 install --quiet --break-system-packages onnxruntime 2>&1 | tail -3
python3 -c "import onnxruntime as ort; print('onnxruntime', ort.__version__); print('providers', ort.get_available_providers())"
echo ""
echo "=== 2. colcon build ==="
source /opt/ros/humble/setup.bash
cd /mnt/d/Projects/uav-rk3588-prep/ros2_ws
rm -rf build install log
time colcon build --symlink-install 2>&1 | tail -25
echo ""
echo "=== 3. 结果 ==="
ls install/ 2>/dev/null
source install/setup.bash 2>/dev/null && ros2 pkg list 2>/dev/null | grep uav