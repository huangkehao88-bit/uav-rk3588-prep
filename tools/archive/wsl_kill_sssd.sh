#!/bin/bash
# 杀掉卡住的 sssd adduser 交互
pkill -9 -f "sssd-common.postinst" 2>/dev/null
pkill -9 -f "^adduser" 2>/dev/null
pkill -9 adduser 2>/dev/null
sleep 4
echo "=== 当前 dpkg 状态 ==="
pgrep -c dpkg || echo 0
echo "=== 日志尾 ==="
tail -5 /tmp/dpkg_cfg.log 2>/dev/null
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo ""
echo "=== 若 dpkg 已退出，重跑一轮 ==="
if ! pgrep dpkg > /dev/null; then
  echo "dpkg 未在跑，重新启动"
  rm -f /tmp/dpkg_done
  export DEBIAN_FRONTEND=noninteractive
  nohup bash -c 'dpkg --configure -a >> /tmp/dpkg_cfg.log 2>&1; echo DONE > /tmp/dpkg_done' > /dev/null 2>&1 &
  sleep 3
  pgrep -c dpkg || echo 0
fi