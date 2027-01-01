#!/bin/bash
# 验证 WSL2 里的 ROS2 + Gazebo + 图形栈
set +e
source /opt/ros/humble/setup.bash
echo "===== ROS2 ====="
ros2 --help 2>&1 | head -3
echo "ROS_DISTRO = $ROS_DISTRO"
echo ""
echo "===== WSLg 图形环境 ====="
echo "DISPLAY          = $DISPLAY"
echo "WAYLAND_DISPLAY  = $WAYLAND_DISPLAY"
echo "XDG_RUNTIME_DIR  = $XDG_RUNTIME_DIR"
echo ""
echo "===== Gazebo ====="
which gz
gz sim --versions 2>&1 | head -6
echo ""
echo "===== 图形设备 ====="
ls -l /dev/dri 2>/dev/null || echo "无 /dev/dri（走 WSLg 的 D3D12 转译，不依赖 /dev/dri）"
echo "--- GPU ---"
nvidia-smi -L 2>/dev/null || echo "nvidia-smi 不可用"
echo ""
echo "===== OpenGL 库 ====="
dpkg -l | grep -E "libgl1|mesa|libegl" | awk '{print $2, $3}' | head -8
