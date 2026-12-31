#!/usr/bin/env bash
# ROS2 Humble（Ubuntu 22.04 jammy）+ 无人机视觉常用包
# 国内网络版：官方 ROS 公钥 + 中科大镜像源（packages.ros.org / 清华源在只有 IPv4 的
# VMware NAT 环境里常因只解析到 IPv6 而不可达，实测中科大 IPv4 正常）
set -euo pipefail

if [ -f /opt/ros/humble/setup.bash ]; then
  echo "==> 已装 ROS2 Humble，跳过安装"
else
  echo "==> [1/5] 全局强制 IPv4（这台虚拟机只有 IPv4 NAT）"
  echo 'Acquire::ForceIPv4 "true";' | sudo tee /etc/apt/apt.conf.d/99ipv4 >/dev/null

  echo "==> [2/5] 导入 ROS 公钥（官方 key 2025 年已过期，优先从公钥服务器取刷新版）"
  sudo apt install -y curl gnupg lsb-release
  ROSKEY=C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654
  TMPHOME=$(mktemp -d)
  if GNUPGHOME="$TMPHOME" gpg --keyserver hkp://keyserver.ubuntu.com:80 --recv-keys "$ROSKEY" >/dev/null 2>&1 \
     && GNUPGHOME="$TMPHOME" gpg --export "$ROSKEY" | sudo tee /usr/share/keyrings/ros-archive-keyring.gpg >/dev/null; then
    echo "  已从 keyserver.ubuntu.com 取得刷新版 key（有效期到 2030 年）"
  else
    echo "  取不到刷新版，回退到 packages.ros.org 的 key（可能仍报 EXPKEYSIG）"
    sudo curl -4 -sSL http://packages.ros.org/ros.key -o /usr/share/keyrings/ros-archive-keyring.gpg
  fi
  rm -rf "$TMPHOME"
  echo "  公钥: $(ls -l /usr/share/keyrings/ros-archive-keyring.gpg | awk '{print $5" bytes"}')"

  echo "==> [3/5] 写入中科大 ROS2 源"
  CODENAME=$(. /etc/os-release && echo "${UBUNTU_CODENAME:-jammy}")
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://mirrors.ustc.edu.cn/ros2/ubuntu ${CODENAME} main" \
    | sudo tee /etc/apt/sources.list.d/ros2.list >/dev/null
  cat /etc/apt/sources.list.d/ros2.list
  sudo apt update

  echo "==> [4/5] 装 ROS2 Humble Desktop（约 1.5 GB）"
  sudo apt install -y ros-humble-desktop
fi

echo "==> [5/5] 视觉/无人机常用包"
sudo apt install -y \
  ros-humble-cv-bridge \
  ros-humble-image-transport \
  ros-humble-image-transport-plugins \
  ros-humble-vision-msgs \
  ros-humble-v4l2-camera \
  ros-humble-rosbag2-storage-mcap \
  ros-humble-rqt-image-view \
  ros-humble-mavros \
  ros-humble-mavros-msgs \
  python3-colcon-common-extensions python3-rosdep || true

grep -q "/opt/ros/humble/setup.bash" ~/.bashrc || cat <<'EOF' >> ~/.bashrc

# ROS2 Humble
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID=42
export RCUTILS_COLORIZED_OUTPUT=1
EOF

echo "==> 自检"
# ROS 的 setup.bash 会引用未定义变量，临时关掉 set -u 再 source
set +u
# shellcheck disable=SC1091
source /opt/ros/humble/setup.bash
set -u
ros2 --help >/dev/null && echo "  ros2 CLI ok"
ls /opt/ros/humble/setup.bash

cat <<'TIP'
完成。新开终端或 source ~/.bashrc 后：
  ros2 run demo_nodes_cpp talker     # 冒烟测试
  ros2 topic list
TIP
