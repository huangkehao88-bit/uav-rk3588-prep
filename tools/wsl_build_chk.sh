#!/bin/bash
echo "=== 编译进程 ==="
pgrep -af "waf|cc1plus|g\+\+" | head -4
echo "进程数: $(pgrep -c cc1plus 2>/dev/null || echo 0)"
echo ""
echo "=== 负载 ==="
uptime
echo ""
echo "=== build 目录 ==="
du -sh /opt/ardupilot-src/ardupilot/build/sitl 2>/dev/null
ls -lh /opt/ardupilot-src/ardupilot/build/sitl/bin/ 2>/dev/null || echo "  bin 还没出"