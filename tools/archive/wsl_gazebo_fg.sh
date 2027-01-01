#!/bin/bash
# 前台跑 25 秒，把真实报错抓出来
set +e
source /opt/ros/humble/setup.bash
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
export OGRE_RTT_MODE=Copy

WORLD=/mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
echo "===== 环境 ====="
echo "LIBGL_ALWAYS_SOFTWARE=$LIBGL_ALWAYS_SOFTWARE"
echo "GALLIUM_DRIVER=$GALLIUM_DRIVER"
echo "DISPLAY=$DISPLAY"
echo ""
echo "===== 前台运行 25 秒 ====="
timeout 25 ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 "$WORLD" > /tmp/gz_fg.log 2>&1
echo "退出码 $? (124 = 被 timeout 杀掉，说明活着)"
echo "===== 日志大小 ====="
ls -l /tmp/gz_fg.log
echo "===== 日志内容 ====="
head -50 /tmp/gz_fg.log
