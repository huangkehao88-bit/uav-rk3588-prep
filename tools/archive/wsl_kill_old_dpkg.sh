#!/bin/bash
echo "=== 432 是谁 ==="
ps -p 432 -o pid,ppid,etime,stat,cmd 2>&1 | head -3
echo ""
echo "=== 杀掉旧 dpkg 树 ==="
kill -9 432 2>/dev/null
pkill -9 -f "dpkg --configure" 2>/dev/null
pkill -9 -f "dpkg --status-fd" 2>/dev/null
pkill -9 -f "postinst" 2>/dev/null
sleep 3
echo "=== 残留 dpkg ==="
pgrep -a dpkg | head -5
echo "(空=已清)"
echo ""
echo "=== 清锁（dpkg 全死后才安全）==="
if ! pgrep dpkg > /dev/null; then
  rm -f /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend /var/cache/apt/archives/lock
  echo "锁已清"
  dpkg --configure -a 2>&1 | tail -5 &
  echo "新一轮已启动"
else
  echo "还有 dpkg 在跑，暂不清锁"
fi