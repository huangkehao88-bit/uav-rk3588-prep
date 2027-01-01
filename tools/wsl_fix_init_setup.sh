#!/bin/bash
echo "=== 1. 杀掉首次设置向导 ==="
pkill -9 -f gnome-initial-setup 2>/dev/null
sleep 1
pgrep -a gnome-initial-setup | head -2
echo "(空=已杀)"
echo ""
echo "=== 2. 写初始化完成标记 ==="
mkdir -p /home/hkh/.config
touch /home/hkh/.config/gnome-initial-setup-done
chown -R hkh:hkh /home/hkh/.config
ls -la /home/hkh/.config/gnome-initial-setup-done
echo ""
echo "=== 3. 关掉欢迎弹窗 ==="
runuser -u hkh -- env DISPLAY=:10.0 XDG_RUNTIME_DIR=/run/user/1000 gsettings set org.gnome.shell welcome-dialog-last-shown-version '99.0' 2>&1 | head -3
echo ""
echo "=== 4. 当前会话进程 ==="
pgrep -u hkh -a "gnome-shell|gnome-session" | head -4