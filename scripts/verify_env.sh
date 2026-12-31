#!/usr/bin/env bash
# 环境自检：一条命令看清「已就绪 / 缺什么」。
# 不安装任何东西，只检查。
set -uo pipefail

PASS=0
FAIL=0

check() { # check "名称" "命令" "期望片段"
  local name="$1" cmd="$2" want="${3:-}"
  local out
  if out=$(eval "${cmd}" 2>&1); then
    if [ -z "${want}" ] || echo "${out}" | grep -q "${want}"; then
      printf '  [ OK ] %-26s %s\n' "${name}" "$(echo "${out}" | head -n1 | cut -c1-60)"
      PASS=$((PASS+1))
      return 0
    fi
  fi
  printf '  [缺失] %-26s %s\n' "${name}" "$(echo "${out:-无输出}" | head -n1 | cut -c1-60)"
  FAIL=$((FAIL+1))
  return 1
}

echo "===== 系统 ====="
check "Ubuntu 版本"        "lsb_release -ds"                "22.04"
check "内核"              "uname -r"
check "CPU 核数"          "nproc"
check "内存(GB)"          "free -g | awk '/^Mem:/{print \$2}'"
check "磁盘可用(GB)"      "df -BG --output=avail / | tail -n1 | tr -d 'G '"

echo
echo "===== 基础工具 ====="
check "gcc"               "gcc --version"                  "gcc"
check "cmake"             "cmake --version"                "cmake version"
check "git"               "git --version"                  "git version"
check "python3"           "python3 --version"              "Python 3"
check "pip"               "python3 -m pip --version"       "pip"
check "ffmpeg"            "ffmpeg -version"                "ffmpeg version"
check "v4l2-ctl"          "v4l2-ctl --version"             "v4l2"
check "aarch64-gcc"       "aarch64-linux-gnu-gcc --version" "aarch64"

echo
echo "===== ROS2 ====="
check "ros2 CLI"          "bash -lc 'source /opt/ros/humble/setup.bash 2>/dev/null; ros2 --help >/dev/null && echo humble-ok'" "humble-ok"
check "colcon"            "bash -lc 'source /opt/ros/humble/setup.bash 2>/dev/null; colcon version-check >/dev/null 2>&1; colcon --help >/dev/null && echo colcon-ok'" "colcon-ok"
check "cv_bridge"         "bash -lc 'source /opt/ros/humble/setup.bash 2>/dev/null; python3 -c \"import cv_bridge\" 2>/dev/null && echo cvbridge-ok'" "cvbridge-ok"
check "mavros"            "bash -lc 'source /opt/ros/humble/setup.bash 2>/dev/null; ros2 pkg list 2>/dev/null | grep -x mavros'" "^mavros$"

echo
echo "===== RKNN（模型转换）====="
if [ -d "${HOME}/venvs/rknn" ]; then
  check "rknn-toolkit2" \
    "bash -lc 'source ${HOME}/venvs/rknn/bin/activate; python -c \"from rknn.api import RKNN; print(\\\"rknn ok\\\")\"'" "rknn ok"
  check "onnxruntime" \
    "bash -lc 'source ${HOME}/venvs/rknn/bin/activate; python -c \"import onnxruntime as o; print(o.__version__)\"'"
else
  printf '  [缺失] %-26s %s\n' "rknn venv" "还没跑 30-rknn.sh"
  FAIL=$((FAIL+1))
fi

echo
echo "===== 训练/推理侧（可选，装在 yolo venv 里）====="
YPY="${HOME}/venvs/yolo/bin/python"
check "opencv (python)"   "python3 -c 'import cv2; print(cv2.__version__)'"
# torch/ultralytics 是按需装在 venv 里的（3 GB，系统 python 不装），所以查 venv
if [ -x "$YPY" ]; then
  check "ultralytics (venv)" "PYTHONPATH= $YPY -c 'import ultralytics; print(ultralytics.__version__)'"
  check "torch (venv)"       "PYTHONPATH= $YPY -c 'import torch; print(torch.__version__, \"cuda:\"+str(torch.cuda.is_available()))'"
else
  printf '  [缺失] %-26s %s\n' "yolo venv" "还没建（需要导 ONNX/换模型时才要，跑 50-board-link.sh 或手工建）"
  FAIL=$((FAIL+1))
fi

echo
echo "===== 仿真（可选）====="
check "ardupilot 源码"    "test -d ${HOME}/Projects/ardupilot && echo present"
check "sim_vehicle.py"    "test -f ${HOME}/Projects/ardupilot/Tools/autotest/sim_vehicle.py && echo present"

echo
echo "========== 小结 =========="
echo "  就绪 ${PASS} 项 / 缺失 ${FAIL} 项"
echo "  硬性要求（前两节 + RKNN 三项）全绿就可以开始第 1–2 周的工作；"
echo "  训练侧、仿真侧缺了不影响 RKNN 链路。"
[ "${FAIL}" -eq 0 ] && echo "  全部就绪 ✅" || echo "  按上面 [缺失] 的项补：缺什么跑对应 scripts/NN-*.sh"
