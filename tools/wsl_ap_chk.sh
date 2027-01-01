#!/bin/bash
echo "=== clone 状态 ==="
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null
pgrep -f "git clone" >/dev/null && echo "还在跑" || echo "已结束"
cd /opt/ardupilot-src/ardupilot 2>/dev/null && git log -1 --format="%h %ci" 2>/dev/null
echo ""
echo "=== 目录结构是否完整 ==="
ls /opt/ardupilot-src/ardupilot 2>/dev/null | head -12
echo ""
echo "=== 有无 waf ==="
ls -la /opt/ardupilot-src/ardupilot/waf 2>/dev/null