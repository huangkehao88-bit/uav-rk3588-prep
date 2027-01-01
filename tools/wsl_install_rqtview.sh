#!/bin/bash
set +e
echo "===== 搜索 rqt 图像相关包 ====="
apt-cache search rqt 2>/dev/null | grep -iE "image|view" | head -10
echo ""
echo "===== 直接尝试安装 ====="
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y ros-humble-rqt-image-view 2>&1 | tail -8
echo ""
echo "===== 验证 ====="
ls /opt/ros/humble/bin/ | grep -i "image" || echo "仍然没有"
echo "----- 或者用 ros2 run -----"
ros2 pkg list 2>/dev/null | grep -i "image_view\|rqt_image"
