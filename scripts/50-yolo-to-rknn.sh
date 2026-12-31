#!/bin/bash
# 一条命令跑完：YOLO 权重 → ONNX(opset12) → 拆输出头 → RKNN INT8 → 三路验证
#
# 为什么这么长：这条链上有四个坑（详见 docs/rk3588-deploy-traps.md），
# 少一步就得到「能转但不出框」的模型。脚本把四步全固化下来。
#
# 用法：
#   MODEL=yolo11n CALIB=~/datasets/coco128/images/train2017 bash 50-yolo-to-rknn.sh
#   MODEL=yolov8n                                        bash 50-yolo-to-rknn.sh
#
# 前置：scripts/30-rknn.sh 已跑过（~ 有 rknn 环境）；能联网下权重
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL="${MODEL:-yolo11n}"
WORK="${WORK:-$HOME/Projects/smoke_rknn}"
CALIB="${CALIB:-$HOME/datasets/coco128/images/train2017}"
PLATFORM="${PLATFORM:-rk3588}"
# YOLO11 的 C2PSA(attention) 会让 toolkit 2.5.0 的两条融合规则崩掉
DISABLE="${DISABLE:-seperate_conv_rs_split,fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa}"

mkdir -p "$WORK"
cd "$WORK"

echo "===== 1/5 训练/导出环境 ====="
if [ ! -x "$HOME/venvs/yolo/bin/python" ]; then
  python3 -m venv "$HOME/venvs/yolo"
  "$HOME/venvs/yolo/bin/pip" install -q --upgrade pip
  "$HOME/venvs/yolo/bin/pip" install -q torch==2.4.0 torchvision==0.19.0 \
    --index-url https://download.pytorch.org/whl/cpu
  "$HOME/venvs/yolo/bin/pip" install -q "numpy<2" ultralytics onnx onnxslim onnxruntime
fi
source "$HOME/venvs/yolo/bin/activate"

echo "===== 2/5 权重 + ONNX 导出（opset 12）====="
[ -f "$MODEL.pt" ] || curl -4 -L --retry 3 -o "$MODEL.pt" \
  "https://github.com/ultralytics/assets/releases/download/v8.3.0/$MODEL.pt"
yolo export model="$MODEL.pt" format=onnx opset=12 imgsz=640 simplify=True

echo "===== 3/5 拆输出头（框 / 分数各自量化）====="
python "$REPO/examples/split_yolo_head.py" --src "$MODEL.onnx" --dst "${MODEL}_split.onnx"

echo "===== 4/5 转 RKNN INT8 ====="
deactivate
source "$HOME/venvs/rknn/bin/activate"
python "$REPO/examples/onnx2rknn.py" \
  --onnx "${MODEL}_split.onnx" --out "${MODEL}_${PLATFORM}.rknn" \
  --platform "$PLATFORM" --calib "$CALIB" --calib-limit 128 \
  --disable-rules "$DISABLE" \
  --sim --compare --compare-imgs "$CALIB" --det-compare

echo "===== 5/5 产物 ====="
ls -lh "${MODEL}_${PLATFORM}.rknn"
echo "下一步：板子到了 scp 上去，用 examples/ros2_detector_node.py -p backend:=rknn 直接跑"
