#!/bin/bash
echo "=== 当前进程 ==="
pgrep -a -x xrdp || echo "  xrdp 不在"
pgrep -a -x xrdp-sesman || echo "  sesman 不在"
echo ""
echo "=== 清理 ==="
pkill -9 -x xrdp 2>/dev/null
pkill -9 -x xrdp-sesman 2>/dev/null
sleep 2
rm -f /var/run/xrdp/*.pid 2>/dev/null
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo "=== daemon 模式启动 ==="
/usr/sbin/xrdp-sesman
sleep 2
/usr/sbin/xrdp
sleep 3
echo "=== 结果 ==="
pgrep -a -x xrdp
pgrep -a -x xrdp-sesman
ss -tln 2>/dev/null | grep 3390
echo ""
echo "=== TCP 自测 ==="
timeout 3 bash -c 'cat < /dev/null > /dev/tcp/127.0.0.1/3390' && echo "  端口可连" || echo "  连不上"