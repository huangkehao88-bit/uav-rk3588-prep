#!/usr/bin/env bash
# 基础工具链：编译、Python、交叉编译、视频/图像工具。
# 可重复执行；已装的包 apt 会跳过。
set -euo pipefail

echo "==> [1/4] apt 更新"
sudo apt update

echo "==> [2/4] 基础工具"
sudo apt install -y \
  build-essential cmake ninja-build pkg-config \
  git curl wget unzip zip tmux htop tree \
  python3-pip python3-dev python3-venv python3-tk \
  libopenblas-dev liblapack-dev libatlas-base-dev \
  libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 \
  ffmpeg v4l-utils sqlite3

echo "==> [3/4] aarch64 交叉编译（板端 C++ demo 需要）"
sudo apt install -y gcc-aarch64-linux-gnu g++-aarch64-linux-gnu

echo "==> [4/4] 工作目录"
mkdir -p ~/Projects ~/venvs ~/datasets
echo "  ~/Projects  代码（建议 git clone 到这）"
echo "  ~/venvs     各任务的 python 虚拟环境"
echo "  ~/datasets  数据集 / 校准图 / rosbag"

cat <<'TIP'
完成。下一步：
  bash 20-ros2.sh     # ROS2 Humble
  bash 30-rknn.sh     # RKNN-Toolkit2（模型转换）
  bash verify_env.sh  # 自检
TIP
