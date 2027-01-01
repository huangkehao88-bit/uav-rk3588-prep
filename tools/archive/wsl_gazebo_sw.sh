#!/bin/bash
# 关键：WSLg 的 d3d12 后端只有 OpenGL 4.2，Ogre-Next 需要 4.3+ 的 glCopyImageSubData
# 强制走 llvmpipe（OpenGL 4.5）才能跑起来
set +e
source /opt/ros/humble/setup.bash
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe

WORLD=/mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_sim/worlds/gz_uav_demo.sdf
pkill -f "ign-gazebo" 2>/dev/null
sleep 1
echo "===== 启动（llvmpipe 软件渲染 + 双引擎 ogre2）====="
nohup ign gazebo -r --render-engine ogre2 --render-engine-gui ogre2 "$WORLD" > /tmp/gz_wsl_sw.log 2>&1 &
echo "PID $!"
sleep 28
echo "===== 进程 ====="
pgrep -a "ign-gazebo" | head -3 || echo "没有进程"
echo "===== 日志尾部 ====="
tail -15 /tmp/gz_wsl_sw.log
echo "===== 错误关键字 ====="
grep -icE "exception|error" /tmp/gz_wsl_sw.log
