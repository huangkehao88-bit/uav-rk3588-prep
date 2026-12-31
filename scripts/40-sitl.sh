#!/usr/bin/env bash
# ArduPilot SITL（软件在环仿真）：轻量、不需要 Gazebo，适合 8 GB 虚拟机。
#
# 为什么不用 PX4 + Gazebo：PX4 新版强依赖 Gazebo（gz），VMware 里要 3D 加速、
# 内存 12 GB 起，8 GB 的虚拟机跑起来会一直换页。逻辑验证用 ArduPilot SITL 足够。
# 想用 PX4 见文件末尾注释。
set -euo pipefail

SITL_DIR="${HOME}/Projects/ardupilot"

echo "==> [1/3] 依赖"
sudo apt install -y git python3-pip python3-dev python3-setuptools python3-wheel \
  build-essential libtool autoconf automake pkg-config libfuse2 \
  python3-matplotlib python3-lxml python3-pyparsing python3-future

echo "==> [2/3] 源码 + 编译（首次约 15–30 分钟，submodule 有大文件）"
if [ -d "${SITL_DIR}" ]; then
  echo "  已存在 ${SITL_DIR}，跳过 clone"
else
  git clone --recurse-submodules https://github.com/ArduPilot/ardupilot.git "${SITL_DIR}"
fi
cd "${SITL_DIR}"
[ -f .gitmodules ] && git submodule update --init --recursive

# 官方依赖脚本（会装 mavproxy 等）；失败不致命，后面可手动补
Tools/environment_install/install-prereqs-ubuntu.sh -y || echo "!! 官方 prereqs 脚本报错，继续"

echo "==> [3/3] 编译 SITL 版 Copter"
./waf configure --board sitl
./waf copter

cat <<TIP
完成。启动仿真（新终端）：

  cd ~/Projects/ardupilot
  source ~/.profile
  cd Tools/autotest
  ./sim_vehicle.py -v ArduCopter --console --map

然后在第三个终端接 MAVROS：
  ros2 launch mavros apm.launch fcu_url:=udp://:14550@

验证：
  ros2 topic echo /mavros/local_position/pose --once
  ros2 topic hz /mavros/imu/data

内存不够时的降级方案（推荐）：跳过 SITL，用「离线视频 + 假位姿」把
检测→控制 的逻辑先跑通，等板子和飞机到齐再补仿真。

--- 想用 PX4 + Gazebo（需要 ≥12 GB 内存、3D 加速）---
  git clone --recursive https://github.com/PX4/PX4-Autopilot.git ~/Projects/PX4-Autopilot
  cd ~/Projects/PX4-Autopilot && bash Tools/setup/ubuntu.sh
  make px4_sitl gz_x500          # 会拉起 Gazebo
TIP
