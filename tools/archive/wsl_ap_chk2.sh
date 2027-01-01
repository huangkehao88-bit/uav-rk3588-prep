#!/bin/bash
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null
pgrep -f "git clone" >/dev/null && echo "还在跑" || echo "已结束"
cd /opt/ardupilot-src/ardupilot 2>/dev/null && echo "HEAD: $(git log -1 --format='%h %ci' 2>/dev/null)"
ls /opt/ardupilot-src/ardupilot 2>/dev/null | head -10