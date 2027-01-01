#!/bin/bash
echo "=== 1. 测 cv2 + onnxruntime ==="
python3 -c "import numpy; print('numpy', numpy.__version__)" 2>&1 | tail -2
python3 -c "import cv2; print('cv2', cv2.__version__)" 2>&1 | tail -3
python3 -c "import onnxruntime as ort; print('ort', ort.__version__)" 2>&1 | tail -2
echo ""
echo "=== 2. colcon build ==="
source /opt/ros/humble/setup.bash
cd /mnt/d/Projects/uav-rk3588-prep/ros2_ws
rm -rf build install log
colcon build --symlink-install 2>&1 | tail -20
echo ""
echo "=== 3. 结果 ==="
ls install/ 2>/dev/null
source install/setup.bash 2>/dev/null && ros2 pkg list 2>/dev/null | grep uav