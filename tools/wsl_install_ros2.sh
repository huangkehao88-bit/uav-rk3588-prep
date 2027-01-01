#!/bin/bash
# 在 WSL2 的 Ubuntu 22.04 里装 ROS2 Humble + Gazebo Fortress 桥接
# 用法：wsl -d Ubuntu-22.04 bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_install_ros2.sh
set -e
echo "=========== 开始安装 $(date '+%H:%M:%S') ==========="
export DEBIAN_FRONTEND=noninteractive
sudo -E apt-get install -y ros-humble-desktop ros-humble-ros-gz
echo "=========== 安装完成 $(date '+%H:%M:%S') ==========="
echo "----- 版本验证 -----"
source /opt/ros/humble/setup.bash
ros2 --help 2>&1 | head -3
echo "----- gz 命令 -----"
which gz ign 2>/dev/null || true
echo "----- ros_gz 包 -----"
ls /opt/ros/humble/lib/ | grep -i "ros_gz\|parameter_bridge" | head -5 || true
