#!/bin/bash
# 配好 ROS2 Humble 源（阿里云镜像），并确认能解析到包
set -e
echo "===== 写入源 ====="
echo "deb [arch=amd64 signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] https://mirrors.aliyun.com/ros2/ubuntu jammy main" | sudo tee /etc/apt/sources.list.d/ros2.list
echo "===== 更新索引 ====="
sudo apt-get update -qq 2>&1 | tail -4
echo "===== 关键包是否可见 ====="
apt-cache policy ros-humble-desktop | head -4
echo "----- ros-humble-ros-gz（Gazebo 桥接）-----"
apt-cache policy ros-humble-ros-gz 2>/dev/null | head -4
echo "===== 待下载体积预估 ====="
sudo apt-get install -y --no-install-recommends --print-uris ros-humble-desktop 2>/dev/null | tail -1
