#!/bin/bash
echo "=== 进程状态 ==="
ps -eo pid,etime,pcpu,stat,cmd | grep -E "apt-get|dpkg|debconf" | grep -v grep
echo ""
echo "=== dpkg 当前在配哪个包 ==="
cat /var/lib/dpkg/updates/* 2>/dev/null | head -5
ls -t /var/lib/dpkg/info/*.postinst 2>/dev/null | head -3
echo ""
echo "=== term.log 最后 12 行 ==="
tail -12 /var/log/apt/term.log 2>/dev/null
echo ""
echo "=== 是否有 debconf 交互卡住 ==="
pgrep -a debconf | head -3
echo "(空=没有)"
