#!/bin/bash
# 收尾：停 launch（让 patrol_logger 落最后一次盘）-> 打印结果 -> 停 SITL。
#
#   bash scripts/t6-avoid-collect.sh on
#
# 先 INT 再 KILL：patrol_logger 收到 SIGINT 才会在 finally 里再 save 一次，
# 直接 KILL 会丢掉最后几秒的轨迹。
set -u
TAG=${1:-on}
OUT=/tmp/avoid_$TAG

echo "=== 1) 停 launch（SIGINT，让记录器收尾落盘）==="
pkill -INT -f "sitl_demo.launch" 2>/dev/null
sleep 7
pkill -f "sitl_demo.launch" 2>/dev/null
sleep 1

echo "=== 2) 结果 ==="
if [ -f "$OUT/patrol_summary.json" ]; then
    cat "$OUT/patrol_summary.json"
else
    echo "（没有 patrol_summary.json，说明巡检没跑到落盘）"
fi
ls -la "$OUT" 2>/dev/null

echo "=== 3) 关键日志 ==="
grep -E "到达|巡检完成|避让小结|侵入障碍|避障生效|放弃|目标 #" "/tmp/launch_$TAG.log" 2>/dev/null | tail -30

echo "=== 4) 停 SITL ==="
pkill -9 arducopter 2>/dev/null
tmux kill-session -t sitl 2>/dev/null
echo "done ($TAG)"
