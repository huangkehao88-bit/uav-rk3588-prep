#!/usr/bin/env bash
# 第 3 周验收：rosbag2 录制 + 回放闭环，量端到端延迟。
#
# 为什么非要绕这一步：现在节点吃的是「图片目录实时发出来的帧」，那测出来的是
# 「推理耗时」，不是「端到端」。真机上图像来自相机驱动，进 ROS 时已经带了一份 stamp；
# 用 bag 回放才能复现「一帧进来到出框花了多久」，而且录一次可以反复回放，
# 板上拿同一段 bag 跑，虚拟机和板子的数字才可比。
#
# 用法：
#   bash scripts/70-bag-replay.sh                       # 录 + 回放，默认素材 ~/datasets/test40
#   bash scripts/70-bag-replay.sh ~/datasets/test40 ~/bags/test40
#   SKIP_RECORD=1 bash scripts/70-bag-replay.sh         # 已有 bag，只回放
#
# 关键设计：回放必须带 `--clock`，检测节点必须开 use_sim_time。
# 否则 bag 里存的是「录制那一刻」的 stamp，回放时拿 now 去减它，会得到几分钟的假延迟。
# 注意：这里刻意不用 `set -u`。ROS 的 setup.bash 会引用未定义变量
# （AMENT_TRACE_SETUP_FILES 等），开 nounset 会让 source 直接报 unbound variable。
set -o pipefail

REPO="${REPO:-$HOME/uav-rk3588-prep}"
SRC="${1:-$HOME/datasets/test40}"
BAG="${2:-$HOME/bags/test40}"
SECS="${SECS:-12}"                 # 录制时长
RATE="${RATE:-10}"                 # 回放倍速
MODEL="${MODEL:-$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx}"
TILE="${TILE:-0}"
TILE_MODE="${TILE_MODE:-grid}"

source /opt/ros/humble/setup.bash
if [[ ! -f "$REPO/ros2_ws/install/setup.bash" ]]; then
  echo "先构建： cd $REPO/ros2_ws && colcon build --packages-select uav_detector"
  exit 1
fi
source "$REPO/ros2_ws/install/setup.bash"

LOG_REC=$(mktemp /tmp/bagrec.XXXX.log)
LOG_DET=$(mktemp /tmp/detplay.XXXX.log)
PIDS=()
cleanup() { for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null; done; }
trap cleanup EXIT

# ---------- 1. 录 bag ----------
if [[ "${SKIP_RECORD:-0}" != "1" ]]; then
  if [[ -d "$BAG" ]]; then
    BAG="${BAG}_$(date +%H%M%S)"      # 不覆盖已有 bag
  fi
  mkdir -p "$(dirname "$BAG")"
  echo "== 录制 $SECS 秒到 $BAG =="
  python3 "$REPO/examples/video_publisher.py" --source "$SRC" --rate "$RATE" >"$LOG_REC" 2>&1 &
  PIDS+=($!)
  sleep 2
  timeout "$SECS" ros2 bag record -o "$BAG" /camera/image_raw >"$LOG_REC" 2>&1
  kill "${PIDS[0]}" 2>/dev/null
  PIDS=()
  echo "   录制完成：$(du -sh "$BAG" 2>/dev/null | cut -f1)"
fi

[[ -d "$BAG" ]] || { echo "没有 bag 目录：$BAG"; exit 1; }

# ---------- 2. 回放 + 检测 ----------
echo "== 回放 $BAG（--clock，${RATE}×）+ 检测 =="
ros2 run uav_detector detector_node --ros-args \
  -p use_sim_time:=true \
  -p backend:=onnx -p model_path:="$MODEL" \
  -p tile:="$TILE" -p tile_mode:="$TILE_MODE" >"$LOG_DET" 2>&1 &
DET=$!
PIDS+=("$DET")
sleep 4                                    # 等模型加载完，否则前几帧会被丢掉

ros2 bag play "$BAG" --clock 100 --rate "$RATE" >/dev/null 2>&1
sleep 6                                    # 等最后一个统计周期打印
kill "$DET" 2>/dev/null
PIDS=()

echo
echo "===== 检测节点输出（每 5 秒一行）====="
grep -E '帧 \|' "$LOG_DET" || { echo "没抓到统计行，完整日志：$LOG_DET"; tail -20 "$LOG_DET"; exit 1; }
echo
echo "日志：检测 $LOG_DET"
