#!/bin/bash
# 卸载 VMware 后，用图形终端展示 WSL2 完整性检查结果
export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000

nohup xfce4-terminal \
  --geometry=110x42 \
  --title="WSL2 环境验证 - VMware 已卸载" \
  -x bash -c "bash /mnt/d/Projects/uav-rk3588-prep/tools/wsl_verify_after_uninstall.sh; echo; echo '  按 Enter 关闭'; read" \
  > /tmp/verify_term.log 2>&1 &

sleep 3
pgrep -a xfce4-terminal | head -2
