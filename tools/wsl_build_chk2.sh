#!/bin/bash
echo "=== 编译进程 ==="
echo "cc1plus 数量: $(pgrep -c cc1plus 2>/dev/null || echo 0)"
pgrep -af "waf copter" | head -2
echo ""
echo "=== 负载 ==="
uptime
echo ""
echo "=== build 大小 ==="
du -sh /opt/ardupilot-src/ardupilot/build 2>/dev/null
ls -lh /opt/ardupilot-src/ardupilot/build/sitl/bin/ 2>/dev/null || echo "  bin 还没出"
echo ""
echo "=== .o 文件数 ==="
find /opt/ardupilot-src/ardupilot/build -name "*.o" 2>/dev/null | wc -l