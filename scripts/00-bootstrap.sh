#!/usr/bin/env bash
# 一键入口：按顺序跑完 10 → 20 → 30 → verify，每步都会自检。
# 在虚拟机里执行；不需要板子。
#
#   bash 00-bootstrap.sh              # 完整（含 ROS2，约 20 分钟）
#   bash 00-bootstrap.sh --no-ros2    # 只装基础 + RKNN（约 8 分钟）
#   bash 00-bootstrap.sh --with-sitl  # 再装 ArduPilot SITL（+30 分钟）
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DO_ROS2=1
DO_SITL=0
for arg in "$@"; do
  case "${arg}" in
    --no-ros2)   DO_ROS2=0;;
    --with-sitl) DO_SITL=1;;
    *) echo "未知参数 ${arg}"; exit 1;;
  esac
done

banner() { echo; echo "======== $* ========"; }

banner "0/5 前置检查"
if ! command -v lsb_release >/dev/null; then
  echo "!! 找不到 lsb_release，确认这是 Ubuntu 而不是别的发行版"
fi
lsb_release -ds 2>/dev/null || true
if [ "$(id -u)" -eq 0 ]; then
  echo "!! 不要用 root 跑（后面的 venv 和 ~ 会乱），用普通用户 + sudo"
  exit 1
fi
echo "-- 网络 --"
if curl -sS -m 8 -I https://mirrors.tuna.tsinghua.edu.cn >/dev/null 2>&1; then
  echo "  外网可达 ✅"
else
  cat <<'MSG'
  !! 外网不通，先修网络再继续（否则 apt/pip 全失败）：
     1) 宿主机上确认这两个服务在跑：VMware NAT Service、VMnetDHCP
     2) 虚拟机里 sudo dhclient -r && sudo dhclient -v
     3) ip a | grep 192.168.94        # 应该拿到 192.168.94.128 之类
     4) 再试 curl -I https://www.baidu.com
MSG
  exit 1
fi
echo "-- 磁盘 --"
df -h --output=avail "${HOME}" | tail -n1 | awk '{printf "  家目录可用 %s\n", $1}'
AVAIL_GB=$(df -BG --output=avail "${HOME}" | tail -n1 | tr -dc '0-9')
if [ "${AVAIL_GB:-0}" -lt 15 ]; then
  echo "  ⚠ 可用空间不足 15 GB，ROS2 + RKNN 装完可能不够，建议先扩盘"
fi
echo "-- 内存 --"
free -h | awk '/^Mem:/{printf "  总内存 %s\n", $2}'

banner "1/5 基础工具（10-base.sh）"
bash "${HERE}/10-base.sh"

if [ "${DO_ROS2}" -eq 1 ]; then
  banner "2/5 ROS2 Humble（20-ros2.sh，约 15 分钟）"
  bash "${HERE}/20-ros2.sh"
else
  banner "2/5 跳过 ROS2（--no-ros2）"
fi

banner "3/5 RKNN-Toolkit2（30-rknn.sh）"
bash "${HERE}/30-rknn.sh"

if [ "${DO_SITL}" -eq 1 ]; then
  banner "4/5 ArduPilot SITL（40-sitl.sh，约 30 分钟）"
  bash "${HERE}/40-sitl.sh"
else
  banner "4/5 跳过 SITL（要装加 --with-sitl）"
fi

banner "5/5 自检（verify_env.sh）"
bash "${HERE}/verify_env.sh" || true

cat <<'DONE'

全部执行完毕。接下来（板子还没到也能做）：

  1. 装训练/推理侧依赖，导出第一个 ONNX：
       source ~/venvs/rknn/bin/activate
       pip install ultralytics
       yolo export model=yolo11n.pt format=onnx opset=12 imgsz=640 simplify=True

  2. 找 20–50 张真实场景图做校准集，然后转换：
       python ~/Projects/uav-rk3588-prep/examples/onnx2rknn.py \
         --onnx yolo11n.onnx --out yolo11n_rk3588.rknn --platform rk3588 \
         --calib ~/datasets/calib_imgs --sim --perf --compare

  3. 结果填进 docs/results.md
DONE
