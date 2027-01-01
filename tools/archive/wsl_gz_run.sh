#!/bin/bash
# 独立进程启动 Gazebo（软件渲染），供 Windows 侧 Start-Process 调用
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
source /opt/ros/humble/setup.bash
echo "启动时间 $(date '+%H:%M:%S')  DISPLAY=$DISPLAY"
exec ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 \
  /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
