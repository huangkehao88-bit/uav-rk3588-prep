#!/bin/bash
PID=$(pgrep -u hkh -x xfce4-session | head -1)
DBUS=$(tr '\0' '\n' < /proc/$PID/environ | grep '^DBUS_SESSION_BUS_ADDRESS=' | cut -d= -f2-)
DISP=$(tr '\0' '\n' < /proc/$PID/environ | grep '^DISPLAY=' | cut -d= -f2-)
echo "PID=$PID DISPLAY=$DISP"
echo "DBUS=$DBUS"

run_hkh() {
  runuser -u hkh -- env DBUS_SESSION_BUS_ADDRESS="$DBUS" DISPLAY="$DISP" XDG_RUNTIME_DIR=/run/user/1000 "$@"
}

echo ""
echo "=== 测试连接 ==="
run_hkh xfconf-query -c xsettings -p /Net/ThemeName

echo ""
echo "=== backdrop 属性列表 ==="
run_hkh xfconf-query -c xfce4-desktop -l | grep -i -E "backdrop|last-image|image-style"

WP=/usr/share/backgrounds/Jammy-Jellyfish_WP_4096x2304_Grey.png
echo ""
echo "=== 设置壁纸 ==="
for p in $(run_hkh xfconf-query -c xfce4-desktop -l | grep 'last-image'); do
  run_hkh xfconf-query -c xfce4-desktop -p "$p" -s "$WP" && echo "  ok $p"
done
for p in $(run_hkh xfconf-query -c xfce4-desktop -l | grep 'image-style'); do
  run_hkh xfconf-query -c xfce4-desktop -p "$p" -s 5 >/dev/null 2>&1 && echo "  style ok $p"
done

echo ""
echo "=== 设置 Yaru 主题 ==="
run_hkh xfconf-query -c xsettings -p /Net/ThemeName -s "Yaru-dark" && echo "  ThemeName ok"
run_hkh xfconf-query -c xsettings -p /Net/IconThemeName -s "Yaru-dark" && echo "  IconThemeName ok"
run_hkh xfconf-query -c xfwm4 -p /general/theme -s "Yaru-dark" && echo "  xfwm4 theme ok"

echo ""
echo "=== 确认 ==="
run_hkh xfconf-query -c xsettings -p /Net/ThemeName
run_hkh xfconf-query -c xsettings -p /Net/IconThemeName
run_hkh xfconf-query -c xfwm4 -p /general/theme
