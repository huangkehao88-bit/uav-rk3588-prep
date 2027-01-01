#!/bin/bash
W=8788
echo "=== waf 在做啥 ==="
cat /proc/$W/wchan 2>/dev/null; echo ""
cat /proc/$W/status 2>/dev/null | grep -E "^State|^Threads"
echo ""
echo "=== 子进程 ==="
ps --ppid $W -o pid,stat,etime,cmd 2>/dev/null | head -8
echo ""
echo "=== 所有 python/git 相关 ==="
ps aux | grep -E "python3|git" | grep -v grep | head -8
echo ""
echo "=== 有没有卡住的锁 ==="
find /opt/ardupilot-src -name "*.lock" 2>/dev/null | head -5
echo ""
echo "=== waf 最后的输出（build 目录里的日志）==="
find /opt/ardupilot-src/ardupilot/build -name "*.log" 2>/dev/null | head -3