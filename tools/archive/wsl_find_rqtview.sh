#!/bin/bash
set +e
source /opt/ros/humble/setup.bash
echo "===== 包位置 ====="
ls /opt/ros/humble/lib/rqt_image_view/ 2>/dev/null
echo "===== 包可见性 ====="
ros2 pkg list 2>/dev/null | grep -i "image_view"
echo "===== 可执行 ====="
ros2 pkg executables rqt_image_view 2>/dev/null
