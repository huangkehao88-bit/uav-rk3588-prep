#!/bin/bash
# 在 WSL2 里打开 rqt_image_view 看 Gazebo 相机画面
source /opt/ros/humble/setup.bash
export LIBGL_ALWAYS_SOFTWARE=1
export QT_QPA_PLATFORM=xcb
exec ros2 run rqt_image_view rqt_image_view /camera
