#!/bin/bash
# 1. 杀掉当前 dpkg 和 adduser
pkill -9 -f "dpkg --configure" 2>/dev/null
pkill -9 -f "sssd-common.postinst" 2>/dev/null
pkill -9 adduser 2>/dev/null
sleep 3
# 2. 清锁
if ! pgrep dpkg > /dev/null; then
  rm -f /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend
  echo "锁已清"
fi
echo ""
echo "=== 强制移除 sssd 全家 ==="
SSSD=$(dpkg -l 2>/dev/null | awk '/^i[^i]|^i[UF]/{print $2}' | grep -E '^sssd|^libsss|^python3-sss' | tr '\n' ' ')
echo "将移除: $SSSD"
if [ -n "$SSSD" ]; then
  DEBIAN_FRONTEND=noninteractive dpkg --remove --force-remove-reinstreq --force-depends $SSSD 2>&1 | tail -8
fi
echo ""
echo "=== 移除后半装包数 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0