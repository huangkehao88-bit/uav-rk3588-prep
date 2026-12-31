#!/usr/bin/env bash
# 可视化演示（bag 回放版）：把「数据从哪来 → 跑的是什么程序 → 出什么结果」三段同时摆在桌面上。
#
#   窗口①  输入：ros2 bag play      —— 一段录好的 bag 按 1× 重放，顺便打 /camera/image_raw 的频率
#   窗口②  程序：ros2 launch        —— 检测节点，终端里先回显完整命令，下面实时打每 5 秒统计
#   窗口③  结果：live_view          —— 带检测框的画面 + 帧率/框数
#
# 用法：bash scripts/91-demo-bag.sh          # 起
#       bash scripts/91-demo-bag.sh stop     # 收
#
# 两个踩过的坑写在这，省得下次再撞：
#   1. 不用 set -u：ROS 2 的 setup.bash 引用未定义变量（AMENT_TRACE_SETUP_FILES），
#      nounset 会让 source 直接失败。
#   2. gnome-terminal 的 --geometry 在 GNOME/mutter 下经常被忽略，窗口会叠在一起；
#      所以起完统一用 wmctrl 按标题重新摆位。
set -o pipefail
export DISPLAY="${DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-/run/user/$(id -u)/gdm/Xauthority}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
export QT_QPA_PLATFORM=xcb

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL="${MODEL:-$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx}"
BAG="${BAG:-$HOME/bags/test40}"
TILE="${TILE:-0}"
TILE_MODE="${TILE_MODE:-grid}"
RATE="${RATE:-1}"

T1="① 输入：ros2 bag play"
T2="② detector_node"
T3="③ 结果：live_view"

stop_all() {
  pkill -f "[r]os2 launch uav_detector" 2>/dev/null
  pkill -f "[u]av_detector/detector_node" 2>/dev/null
  pkill -f "[l]ive_view.py" 2>/dev/null
  pkill -f "[r]os2 bag play" 2>/dev/null
  sleep 1
  echo "已停止"
}
[ "${1:-}" = "stop" ] && { stop_all; exit 0; }

place() {   # place <标题子串> <x> <y> <w> <h>
  wmctrl -r "$1" -e "0,$2,$3,$4,$5" 2>/dev/null
}

source /opt/ros/humble/setup.bash
source "$REPO/ros2_ws/install/setup.bash" 2>/dev/null
[ -f "$MODEL" ] || { echo "!! 缺模型 $MODEL"; exit 1; }
[ -d "$BAG" ]   || { echo "!! 缺 bag $BAG（先跑 scripts/70-bag-replay.sh 录一段）"; exit 1; }

stop_all

# ② 检测节点（先起，让它先加载模型）
gnome-terminal --window --title="$T2  ← 跑的就是这条命令" -- \
  bash -lc "cd $REPO; echo; echo '=== 执行的命令 ==='; \
    echo \"ros2 launch uav_detector detect.launch.py model_path=$MODEL backend=onnx tile=$TILE tile_mode=$TILE_MODE\"; \
    echo; echo '=== 下面就是它的实时输出 ==='; source /opt/ros/humble/setup.bash; source ros2_ws/install/setup.bash; \
    ros2 launch uav_detector detect.launch.py model_path:=$MODEL backend:=onnx tile:=$TILE tile_mode:=$TILE_MODE \
      annotate_topic:=/detections/image; exec bash" \
  >/dev/null 2>&1 &
sleep 7

# ③ 结果看板：用 rqt_image_view 看节点发布的带框图
# 为什么不用 examples/live_view.py（cv2 窗口）：在这个 Ubuntu 22.04 + Wayland/X11 混合环境里
# cv2 的 imshow 窗口会无输出直接退出（连 faulthandler 都抓不到栈），排查成本比收益高。
# rqt_image_view 是 ROS 官方 Qt 工具，稳定，而且是机器人圈里看图像话题的标准做法。
gnome-terminal --window --title="$T3" -- \
  bash -lc "source /opt/ros/humble/setup.bash; source $REPO/ros2_ws/install/setup.bash; \
    echo '=== 执行的命令 ==='; echo 'ros2 run rqt_image_view rqt_image_view /detections/image'; echo; \
    ros2 run rqt_image_view rqt_image_view /detections/image; exec bash" \
  >/dev/null 2>&1 &
sleep 6

# ① 输入：bag 循环回放
gnome-terminal --window --title="$T1" -- \
  bash -lc "source /opt/ros/humble/setup.bash; source $REPO/ros2_ws/install/setup.bash; \
    echo '=== 回放这段 bag 作为相机输入 ==='; ros2 bag info $BAG | head -7; echo; \
    (sleep 3; ros2 topic hz /camera/image_raw 2>&1 | head -4) & \
    ros2 bag play $BAG --loop --rate $RATE >/dev/null 2>&1; exec bash" \
  >/dev/null 2>&1 &
sleep 6

# 摆位：左半屏三块终端竖排，右半屏放结果画面（1280×800 下算好的坐标）
place "$T2" 0 30 640 330
place "$T3" 0 365 640 200
place "$T1" 0 570 640 200
wmctrl -r "Image View" -e 0,650,30,620,470 2>/dev/null
wmctrl -r "detections/image" -e 0,650,30,620,470 2>/dev/null
wmctrl -a "$T2" 2>/dev/null

echo "起来了：①输入(bag) ②检测节点 ③结果画面。收尾：bash $0 stop"
