#!/bin/bash
echo "=== Xorg 日志（最新的 xrdp Xorg）==="
ls -la /home/hkh/.xorgxrdp* 2>/dev/null
LOG=$(ls -t /home/hkh/.xorgxrdp*.log 2>/dev/null | head -1)
echo "日志: $LOG"
if [ -n "$LOG" ]; then
  tail -25 "$LOG"
fi
echo ""
echo "=== sockdir ==="
ls -la /var/run/xrdp/sockdir/ 2>&1
echo ""
echo "=== xfce 组件的 DISPLAY ==="
for p in $(pgrep -u hkh -f "xfwm4|xfdesktop|xfce4-session" | head -3); do
  echo "--- pid $p ---"
  tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -E "^DISPLAY|^WAYLAND_DISPLAY"
done
echo ""
echo "=== Xorg 进程 ==="
ps aux | grep -E "Xorg" | grep -v grep