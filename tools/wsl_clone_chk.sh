#!/bin/bash
echo "=== 目录大小 ==="
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null || echo "目录还没建"
echo "=== git 进程 ==="
ps aux | grep -E "git.*clone|git-remote" | grep -v grep | head -3
echo "=== 3 秒后再看大小 ==="
S1=$(du -sm /opt/ardupilot-src/ardupilot 2>/dev/null | cut -f1)
sleep 5
S2=$(du -sm /opt/ardupilot-src/ardupilot 2>/dev/null | cut -f1)
echo "5 秒前: ${S1:-0} MB, 现在: ${S2:-0} MB"