#!/bin/bash
echo "=== ArduPilot clone 状态 ==="
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null
pgrep -f "git clone" >/dev/null && echo "还在跑" || echo "已结束"
cd /opt/ardupilot-src/ardupilot 2>/dev/null && git log -1 --format="%h %ci %s" 2>/dev/null | head -1
echo ""
echo "=== 检测性能汇总（最近 6 条）==="
grep "帧 |" /tmp/demo/det2.log | tail -6