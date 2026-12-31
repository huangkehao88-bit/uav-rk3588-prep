#!/usr/bin/env bash
# RKNN-Toolkit2：ONNX → RKNN 转换工具（跑在 x86 Ubuntu / 本虚拟机里）
# 两个坑都在这里处理掉了：
#   1) rknn-toolkit2 默认依赖 torch，PyPI 的 linux torch 会连带拉 nvidia-cu12（约 3 GB）→ 改用 CPU 轮子
#   2) 它锁死了 numpy<=1.26.4 / onnx<=1.18 / protobuf<=4.25.4，且 setuptools>=81 移除了 pkg_resources
#      → 全部按 requirements 固定版本
set -euo pipefail

VENV="${HOME}/venvs/rknn"

echo "==> [1/5] 重建虚拟环境 ${VENV}"
python3 -m venv --clear "${VENV}"
# shellcheck disable=SC1091
source "${VENV}/bin/activate"
python -m pip install -q --upgrade pip

echo "==> [2/5] setuptools 降到带 pkg_resources 的版本"
pip install -q "setuptools<81" wheel

echo "==> [3/5] 按 rknn-toolkit2 2.5.0 的约束装依赖"
pip install -q \
  "numpy==1.26.4" \
  "onnx==1.16.1" \
  "protobuf==4.25.4" \
  "opencv-python==4.10.0.84" \
  "onnxruntime==1.18.1" \
  onnxsim psutil ruamel.yaml fast-histogram coloredlogs scipy tqdm flatbuffers

echo "==> [4/5] 装 rknn-toolkit2 本体 + CPU 版 torch"
pip install -q --no-deps rknn-toolkit2
pip install -q torch==2.4.0 --index-url https://download.pytorch.org/whl/cpu

echo "==> [5/5] 自检"
python - <<'PY'
from rknn.api import RKNN
import onnx, onnxruntime, numpy, cv2, torch
print(f"  rknn-toolkit2 ok | onnx {onnx.__version__} | ort {onnxruntime.__version__} "
      f"| numpy {numpy.__version__} | cv2 {cv2.__version__} | torch {torch.__version__}")
rk = RKNN(verbose=False)
rk.release()
print("  RKNN() 可实例化")
PY

cat <<'TIP'
完成。用法：
  source ~/venvs/rknn/bin/activate
  python ~/uav-rk3588-prep/examples/onnx2rknn.py --onnx yolo11n.onnx \
      --out yolo11n_rk3588.rknn --platform rk3588 --calib calib.txt --sim

注意：模拟器给的延迟数字不可信（是 CPU 模拟），只能用来验「能否转换」和「量化精度」。
TIP
