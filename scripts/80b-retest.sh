#!/bin/bash
# 训练完之后的精度重测（WSL2 侧）。
#
# 前提：Windows 侧已经跑过 80a-export-onnx.ps1，导出了 best_{640,512,416,320}_split.onnx
#       和 refs.json。这里用 rknn venv 做量化对比，因为 rknn-toolkit2 只装在这边。
#
# 用法：
#   bash scripts/80b-retest.sh                 # 默认跑 full_b12_100e
#   bash scripts/80b-retest.sh 实验名          # 跑别的 run 目录
set -o pipefail

REPO=/mnt/d/Projects/uav-rk3588-prep
RUN=${1:-full_b12_100e}
ONNX_DIR=$REPO/runs/$RUN/onnx
REF=$REPO/runs/$RUN/refs.json
VAL=/mnt/d/datasets/visdrone_yolo/images/val
TRAIN=/mnt/d/datasets/visdrone_yolo/images/train
MOSAIC_DIR=/mnt/d/datasets/mosaic_eval
PY=$HOME/venvs/rknn/bin/python

cd "$REPO" || { echo "!! 进不去 $REPO"; exit 1; }

echo "=============================================="
echo " 重测 run=$RUN"
echo "=============================================="

# ---- 前置检查：缺东西就别跑了，跑一半更浪费时间 ----
missing=0
for f in "$ONNX_DIR/best_640_split.onnx" "$REF"; do
    if [ ! -f "$f" ]; then
        echo "!! 缺 $f"
        missing=1
    fi
done
if [ ! -d "$VAL" ]; then
    echo "!! 缺测试图目录 $VAL"
    missing=1
fi
if [ "$missing" = "1" ]; then
    echo
    echo "先在 Windows 跑：powershell -File scripts\\80a-export-onnx.ps1 -Run $RUN"
    exit 1
fi

echo "ONNX 目录 : $ONNX_DIR"
echo "基准 refs : $REF"
echo "测试图    : $(ls "$VAL" | wc -l) 张"
echo "校准图    : $(ls "$TRAIN" | wc -l) 张"
[ -f "$MOSAIC_DIR/mosaic_meta.json" ] && echo "拼图基准  : 有，会跑切片实验" || echo "拼图基准  : 没有，跳过拼图部分"
echo

# ---- D3：分辨率消融（fp32 / RKNN 浮点 / INT8）----
echo "=============================================="
echo " D3 分辨率消融 + 量化对比（约 1 小时）"
echo "=============================================="
MOSAIC_ARG=""
[ -f "$MOSAIC_DIR/mosaic_meta.json" ] && MOSAIC_ARG="--mosaic-meta $MOSAIC_DIR/mosaic_meta.json"

$PY examples/bench_matrix.py \
    --onnx-dir "$ONNX_DIR" \
    --stem best \
    --test "$VAL" \
    --ref "$REF" \
    --calib "$TRAIN" \
    $MOSAIC_ARG \
    --out "runs/$RUN/bench.json"
rc=$?
if [ $rc -ne 0 ]; then
    echo "!! bench_matrix 失败（退出码 $rc）"
    exit $rc
fi

# ---- D4：三档切片曲线 ----
echo
echo "=============================================="
echo " D4 整图 / 2x2 / 3x3 三档切片（约 10 分钟）"
echo "=============================================="
$PY examples/bench_tile.py \
    --model "$ONNX_DIR/best_640_split.onnx" \
    --backend onnx \
    --test "$VAL" \
    --n 40 \
    --out "runs/$RUN/bench_tile.json"
rc=$?
if [ $rc -ne 0 ]; then
    echo "!! bench_tile 失败（退出码 $rc）"
    exit $rc
fi

echo
echo "=============================================="
echo " 完成"
echo "=============================================="
ls -la "runs/$RUN/bench.json" "runs/$RUN/bench_tile.json" 2>/dev/null
echo
echo "下一步：把这两个 json 的数字和 docs/results.md 里的旧值对比，"
echo "        旧值（16.7% / 30.0% / 37.2%）是在 COCO 权重上测的，全部作废。"
