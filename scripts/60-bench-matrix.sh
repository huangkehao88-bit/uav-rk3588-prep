#!/bin/bash
# 分辨率消融 + 小目标（拼图）实验：一条命令出表、出图
#
# 回答两个上板前必须定下来的问题：
#   1. 输入用 640 还是 416/320？掉多少召回、省多少耗时、模型小多少；
#   2. 高空视角下小目标掉得厉害怎么办——切片推理能捞回多少、代价几倍。
#
# 用法：
#   bash 60-bench-matrix.sh              # 全跑（4 个分辨率，约 20–40 分钟）
#   SIZES=640,416 bash 60-bench-matrix.sh
#   SKIP_REF=1 bash 60-bench-matrix.sh   # 复用已有 refs.json / ONNX
#
# 前置：30-rknn.sh 跑过（两个 venv 都在）、有 coco128 与 yolo11n.pt
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${WORK:-$HOME/Projects/smoke_rknn}"
DATA="${DATA:-$HOME/datasets}"
COCO="${COCO:-$WORK/coco128/images/train2017}"
WEIGHTS="${WEIGHTS:-$WORK/yolo11n.pt}"
SIZES="${SIZES:-640,512,416,320}"
TEST="$DATA/test40"
CALIB="$DATA/calib40"
MOSAIC="$DATA/mosaic"
SKIP_REF="${SKIP_REF:-0}"

# ---------- 0. 切分数据：校准集与测试集必须不重叠 ----------
# 校准集和测试集用同一批图，量化「精度损失」就会被校准本身掩盖——这是最容易糊弄自己的地方。
if [ ! -d "$TEST" ]; then
  echo "== 切分 coco128：前 40 张做校准，后 40 张做测试"
  mkdir -p "$TEST" "$CALIB"
  ls "$COCO"/*.jpg | head -40   | xargs -I{} ln -sf {} "$CALIB"/
  ls "$COCO"/*.jpg | tail -40   | xargs -I{} ln -sf {} "$TEST"/
fi
echo "== 测试 $(ls "$TEST" | wc -l) 张 / 校准 $(ls "$CALIB" | wc -l) 张"

# ---------- 1. 官方基准 + 多分辨率 ONNX ----------
if [ "$SKIP_REF" = "0" ]; then
  echo "== [1/4] 官方 predict 基准 + 导出 ${SIZES} ONNX（yolo venv）"
  # shellcheck disable=SC1091
  source "$HOME/venvs/yolo/bin/activate"
  python "$REPO/examples/make_ref.py" --weights "$WEIGHTS" --test "$TEST" \
    --out-dir "$WORK" --export-imgsz "$SIZES" --ref "$WORK/refs.json" \
    --mosaic-dir "$MOSAIC" --mosaic-groups 10
  deactivate
else
  echo "== 跳过基准（复用 $WORK/refs.json）"
fi

# shellcheck disable=SC1091
source "$HOME/venvs/rknn/bin/activate"

# ---------- 2. 拆输出头（INT8 必须） ----------
echo "== [2/4] 拆输出头"
for s in ${SIZES//,/ }; do
  if [ -f "$WORK/yolo11n_${s}.onnx" ]; then
    python "$REPO/examples/split_yolo_head.py" --src "$WORK/yolo11n_${s}.onnx" \
      --dst "$WORK/yolo11n_${s}_split.onnx" --nc 80 | tail -2
  else
    echo "!! 缺 yolo11n_${s}.onnx（先跑 [1/4]）"
  fi
done

# ---------- 3. 量化 + 评测 ----------
echo "== [3/4] 逐分辨率构建 INT8 并评测"
python "$REPO/examples/bench_matrix.py" --onnx-dir "$WORK" --stem yolo11n \
  --test "$TEST" --ref "$WORK/refs.json" --calib "$CALIB" \
  --imgsz-list "$SIZES" --mosaic-meta "$MOSAIC/mosaic_meta.json" \
  --out "$WORK/bench.json" --md "$WORK/bench.md"

# ---------- 4. 出图 ----------
echo "== [4/4] 画图"
mkdir -p "$WORK/assets"
python "$REPO/examples/plot_results.py" --json "$WORK/bench.json" --out "$WORK/assets/bench.png"

echo
echo "===== 结果 ====="
cat "$WORK/bench.md"
echo "图：$WORK/assets/bench.png"
