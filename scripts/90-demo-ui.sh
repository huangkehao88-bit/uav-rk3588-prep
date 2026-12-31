#!/bin/bash
# 一键起「可视化演示」：图像源 + 检测节点 + 实时看板窗口
#
# 场景：板子和无人机都没到，但要给人看「链路到底在跑什么」。
# 三个窗口各说明一段流程：
#   ① image_source  （后台）     —— 顶替相机，把图片/视频按固定频率发出来
#   ② detector_node （终端）     —— 订阅图像、推理、打每 5 秒的耗时统计
#   ③ live_view     （窗口）     —— 订阅 /detections/image，画面上叠帧率和框数
#
# 用法：
#   bash 90-demo-ui.sh                      # 默认用 coco8 val 当素材，10 Hz
#   SRC=~/Videos/drone.mp4 bash 90-demo-ui.sh
#   bash 90-demo-ui.sh stop                 # 收掉所有窗口和进程
#
# 前置：20-ros2.sh、30-rknn.sh 已跑过；有 $WORK/yolo11n.onnx
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${WORK:-$HOME/Projects/smoke_rknn}"
SRC="${SRC:-$WORK/coco8/images/val}"
RATE="${RATE:-10}"
MODEL="${MODEL:-$WORK/yolo11n.onnx}"

stop_all() {
  pkill -f "video_[p]ublisher.py" 2>/dev/null
  pkill -f "ros2_[d]etector_node.py" 2>/dev/null
  pkill -f "[l]ive_view.py" 2>/dev/null
  echo "已停止演示进程"
}
[ "${1:-}" = "stop" ] && { stop_all; exit 0; }

export DISPLAY="${DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-/run/user/$(id -u)/gdm/Xauthority}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
export QT_QPA_PLATFORM=xcb      # X11 下 OpenCV 窗口要指定 Qt 平台

source /opt/ros/humble/setup.bash
# shellcheck disable=SC1091
source "$HOME/venvs/rknn/bin/activate"

[ -f "$MODEL" ] || { echo "!! 缺模型 $MODEL，先跑 50-yolo-to-rknn.sh"; exit 1; }

stop_all
sleep 1

echo "① 图像源：$SRC @ ${RATE} Hz"
setsid nohup python "$REPO/examples/video_publisher.py" \
  --source "$SRC" --rate "$RATE" > /tmp/pub.log 2>&1 < /dev/null &
sleep 2

echo "② 检测节点（可见终端）"
gnome-terminal --window --title=detector_node -- bash -lc "
  source /opt/ros/humble/setup.bash
  source $HOME/venvs/rknn/bin/activate
  cd $WORK
  python $REPO/examples/ros2_detector_node.py --ros-args \
    -p backend:=onnx -p model_path:=$MODEL -p annotate_topic:=/detections/image
  exec bash" > /dev/null 2>&1 &
sleep 6

echo "③ 实时看板"
setsid nohup python "$REPO/examples/live_view.py" > /tmp/liveview.log 2>&1 < /dev/null &
sleep 6

echo "完成。看板窗口右上角有帧率，终端每 5 秒打一次平均耗时。"
echo "收尾：bash $0 stop"
