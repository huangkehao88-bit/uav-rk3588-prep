#!/bin/bash
# 用 WSLg 开一个图形终端窗口展示环境验证结果
export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000

# 检查终端
if command -v xfce4-terminal >/dev/null 2>&1; then
  exec xfce4-terminal --geometry=120x45 --title="WSL2 环境验证 - GPU + RKNN" \
    --command="bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_show_env.sh; echo; echo '按 Enter 关闭'; read"
elif command -v xterm >/dev/null 2>&1; then
  exec xterm -geometry 120x45 -T "WSL2 环境验证" \
    -e "bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_show_env.sh; echo; echo '按 Enter 关闭'; read"
else
  echo "没有图形终端，直接输出："
  bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_show_env.sh
fi
