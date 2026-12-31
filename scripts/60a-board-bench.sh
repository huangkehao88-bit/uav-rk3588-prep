#!/usr/bin/env bash
# 上板第一天的一条命令：拿到「单帧多少 ms / 多少 FPS / 会不会热降频 / 2×2 切片扛不扛得住」。
# 用法（在板子上、仓库根目录）：
#   bash scripts/60a-board-bench.sh                          # 用默认路径
#   bash scripts/60a-board-bench.sh ~/models/x.rknn ~/imgs   # 指定模型与测试图目录
#   bash scripts/60a-board-bench.sh ~/models/x.rknn ~/imgs 500   # 少跑几轮（默认 1000）
set -euo pipefail

MODEL="${1:-$HOME/models/yolo11n_640_int8.rknn}"
IMAGES="${2:-$HOME/datasets/test40}"
LOOPS="${3:-1000}"
OUT="${OUT:-$HOME/bench_out}"
mkdir -p "$OUT"

echo "=== 0. 环境自检 ==="
echo "内核 / 板子：$(uname -a)"
if [ -r /proc/device-tree/model ]; then
  echo "板型：$(tr -d '\0' < /proc/device-tree/model)"
fi
if ! python3 -c "import rknnlite" 2>/dev/null; then
  echo "!! 没有 rknnlite。装它（不要装进 venv）："
  echo "   pip3 install rknn_toolkit_lite2-*-cp*-cp*-linux_aarch64.whl --break-system-packages"
  exit 1
fi
python3 - <<'PY'
from rknnlite.api import RKNNLite
print("rknnlite 版本：", getattr(RKNNLite, "__module__", "?"))
PY
echo "NPU 驱动：$(cat /sys/kernel/debug/rknpu/version 2>/dev/null || echo '读不到（需 root，或驱动 <0.9.2）')"
echo ""

[ -f "$MODEL" ] || { echo "!! 模型不存在：$MODEL"; exit 1; }
[ -d "$IMAGES" ] || { echo "!! 测试图目录不存在：$IMAGES"; exit 1; }

echo "=== 1. 整图 640，单帧延迟 ==="
python3 examples/bench_board.py --model "$MODEL" --images "$IMAGES" --loops "$LOOPS" \
  --json "$OUT/bench_board_tile1.json" || echo "!! 单帧这步失败了，看上面的报错"

echo ""
echo "=== 2. 2×2 切片，4 片推理总耗时 ==="
python3 examples/bench_board.py --model "$MODEL" --images "$IMAGES" --loops "$((LOOPS / 2))" \
  --tile 2 --json "$OUT/bench_board_tile2.json" || echo "!! 切片这步失败了（可能越界或内存不够）"

echo ""
echo "=== 3. 单核 vs 三核（看算力是不是被核数卡住）==="
python3 examples/bench_board.py --model "$MODEL" --images "$IMAGES" --loops 300 \
  --core-mask 0 --json "$OUT/bench_board_core1.json" || echo "!! 单核这步失败"

echo ""
echo "=== 汇总 ==="
python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
d = Path(sys.argv[1])
rows = []
for f, label in [("bench_board_tile1.json", "整图 tile=1"),
                 ("bench_board_tile2.json", "切片 tile=2"),
                 ("bench_board_core1.json", "整图 单核")]:
    p = d / f
    if not p.exists():
        continue
    j = json.loads(p.read_text())
    rows.append((label, j["infer"]["median"], j["infer"]["fps"], j["infer"]["p95"],
                 j["npu_after"]["temp_c"], j["size_mb"]))
print(f"{'配置':<14}{'推理中位(ms)':>13}{'FPS':>8}{'p95(ms)':>10}{'温度(℃)':>10}{'体积(MB)':>10}")
for r in rows:
    print(f"{r[0]:<14}{r[1]:>13.2f}{r[2] if r[2] else '-':>8}{r[3]:>10.2f}{str(r[4] or 'n/a'):>10}{r[5]:>10}")
print("\n把这三行贴进 docs/results.md 的「端到端（板端）」表，填空就完成了。")
PY
