#!/bin/bash
echo "=== ros2_ws 结构 ==="
find /mnt/d/Projects/uav-rk3588-prep/ros2_ws -maxdepth 3 -type d 2>/dev/null | head -20
echo ""
echo "=== 包 ==="
ls -la /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/ 2>/dev/null
echo ""
echo "=== uav_detector 内容 ==="
find /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src -name "*.py" -o -name "package.xml" -o -name "setup.py" 2>/dev/null | head -15
echo ""
echo "=== Python 现状 ==="
python3 --version
python3 -c "import numpy; print('numpy', numpy.__version__)" 2>&1 | head -1
python3 -c "import cv2; print('cv2', cv2.__version__)" 2>&1 | head -1
python3 -c "import onnxruntime; print('ort', onnxruntime.__version__)" 2>&1 | head -1
echo ""
echo "=== ROS2 ==="
ls /opt/ros/humble/setup.bash 2>/dev/null && echo "ROS2 已装"