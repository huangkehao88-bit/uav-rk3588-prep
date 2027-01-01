#!/bin/bash
echo "=== gnome-shell 的环境 ==="
GPS=$(pgrep -u hkh -f "gnome-shell$" | head -1)
echo "gnome-shell pid: $GPS"
if [ -n "$GPS" ]; then
  tr '\0' '\n' < /proc/$GPS/environ | grep -E "^DISPLAY|^WAYLAND|^XDG_SESSION_TYPE|^LIBGL|^GALLIUM|^XDG_RUNTIME" 
fi
echo ""
echo "=== gnome-session-binary 环境 ==="
GSP=$(pgrep -u hkh -f "gnome-session-binary" | head -1)
if [ -n "$GSP" ]; then
  tr '\0' '\n' < /proc/$GSP/environ | grep -E "^DISPLAY|^WAYLAND|^XDG_SESSION"
fi
echo ""
echo "=== 当前 .xsession ==="
cat /home/hkh/.xsession
echo ""
echo "=== xrdp startwm.sh 关键行 ==="
grep -vE "^#|^$" /etc/xrdp/startwm.sh | head -20
echo ""
echo "=== Xorg 日志尾（xrdp）==="
tail -15 /home/hkh/.xorgxrdp.10.log 2>/dev/null || ls /home/hkh/.xorgxrdp* 2>/dev/null