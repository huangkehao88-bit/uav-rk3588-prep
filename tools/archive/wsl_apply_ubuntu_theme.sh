#!/bin/bash
PID=$(pgrep -u hkh -x xfce4-session | head -1)
echo "xfce4-session pid = $PID"
if [ -z "$PID" ]; then echo "会话没在跑"; exit 1; fi
DBUS=$(tr '\0' '\n' < /proc/$PID/environ | grep '^DBUS_SESSION_BUS_ADDRESS=' | cut -d= -f2-)
DISP=$(tr '\0' '\n' < /proc/$PID/environ | grep '^DISPLAY=' | cut -d= -f2-)
echo "DISPLAY=$DISP"
echo "DBUS=$DBUS"
export DBUS_SESSION_BUS_ADDRESS="$DBUS"
export DISPLAY="$DISP"

echo ""
echo "=== 当前 xfce4-desktop 里所有 backdrop 属性 ==="
xfconf-query -c xfce4-desktop -l | grep -i backdrop

WP=/usr/share/backgrounds/Jammy-Jellyfish_WP_4096x2304_Grey.png
echo ""
echo "=== 设置壁纸 ==="
for p in $(xfconf-query -c xfce4-desktop -l | grep 'last-image'); do
  xfconf-query -c xfce4-desktop -p "$p" -s "$WP" && echo "  ok: $p"
done
# 同时把缩放方式设为拉伸铺满（5 = zoomed）
for p in $(xfconf-query -c xfce4-desktop -l | grep 'image-style'); do
  xfconf-query -c xfce4-desktop -p "$p" -s 5 && echo "  style ok: $p"
done

echo ""
echo "=== 设置 GTK 主题 = Yaru-dark ==="
xfconf-query -c xsettings -p /Net/ThemeName -s "Yaru-dark" && echo "  ThemeName ok"
xfconf-query -c xsettings -p /Net/IconThemeName -s "Yaru-dark" && echo "  IconThemeName ok"

echo ""
echo "=== xfwm4 窗口装饰主题 ==="
ls /usr/share/themes/Yaru-dark/ | head
xfconf-query -c xfwm4 -p /general/theme -s "Yaru-dark" 2>&1 || echo "  (Yaru 无 xfwm4 装饰，保持默认)"
echo ""
echo "=== 最终确认 ==="
xfconf-query -c xsettings -p /Net/ThemeName
xfconf-query -c xsettings -p /Net/IconThemeName
