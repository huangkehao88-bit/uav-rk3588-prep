#!/bin/bash
# 用 WSLg 开图形终端展示环境验证（修正版：用 -x 而非 --command）
export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000

LOG=/tmp/term_open.log
echo "=== 启动 $(date) ===" > "$LOG"
echo "DISPLAY=$DISPLAY" >> "$LOG"

nohup xfce4-terminal \
  --geometry=120x45 \
  --title="WSL2 环境验证 - GPU + RKNN" \
  -x bash -c "bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_show_env.sh; echo; echo '===== 按 Enter 关闭 ====='; read" \
  >> "$LOG" 2>&1 &

sleep 8
echo "--- 进程 ---" >> "$LOG"
pgrep -a xfce4-terminal >> "$LOG" 2>&1
cat "$LOG"
