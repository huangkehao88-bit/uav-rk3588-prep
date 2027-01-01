#!/bin/bash
export LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe
export DISPLAY=${DISPLAY:-:0}
source /opt/ros/humble/setup.bash
WS=/mnt/d/Projects/uav-rk3588-prep/ros2_ws
cd "$WS" && source install/setup.bash
pkill -9 -f "rqt_image_view" 2>/dev/null
sleep 1
echo "=== 起 rqt_image_view（带框图）==="
nohup ros2 run rqt_image_view rqt_image_view /detections/image > /tmp/demo/rqt.log 2>&1 &
echo "pid=$!"
sleep 18
pgrep -f rqt_image_view >/dev/null && echo "rqt 起来了" || (echo "失败"; tail -12 /tmp/demo/rqt.log)
echo ""
echo "=== 检测日志最新 ==="
tail -4 /tmp/demo/det2.log
echo ""
echo "=== ArduPilot clone ==="
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null
pgrep -f "git clone" >/dev/null && echo "进行中" || echo "已结束"