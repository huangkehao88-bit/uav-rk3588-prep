#!/bin/bash
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null || echo "还没"
pgrep -f "git clone" > /dev/null && echo "clone 进行中" || echo "clone 已结束"