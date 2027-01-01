#!/bin/bash
echo "=== 1. 备份现有 wsl.conf ==="
cp /etc/wsl.conf /etc/wsl.conf.bak 2>/dev/null
cat /etc/wsl.conf
echo ""
echo "=== 2. 写新的 wsl.conf（关 systemd，用 boot.command）==="
cat > /etc/wsl.conf <<'EOF'
[boot]
systemd=false
command=/usr/local/bin/wsl-boot.sh

[user]
default=hkh
EOF
cat /etc/wsl.conf
echo ""
echo "=== 3. 写启动脚本 ==="
cat > /usr/local/bin/wsl-boot.sh <<'EOF'
#!/bin/bash
# WSL 启动时手动拉起系统服务（不使用 systemd）
LOG=/var/log/wsl-boot.log
exec >> $LOG 2>&1
echo "=== $(date) wsl-boot start ==="

# 1. 系统 dbus
mkdir -p /run/dbus
chmod 755 /run/dbus
rm -f /run/dbus/pid /run/dbus/system_bus_socket
# 若 dbus 配置依赖 systemd socket activation 会卡住，用独立配置兜底
if timeout 8 dbus-daemon --system --fork; then
  echo "dbus started (system config)"
else
  echo "dbus system config failed, fallback"
  dbus-daemon --config-file=/usr/local/etc/dbus-standalone.conf --fork
fi
sleep 1
ls -la /run/dbus/system_bus_socket >> $LOG 2>&1

# 2. xrdp
mkdir -p /run/xrdp/sockdir
/usr/sbin/xrdp >> $LOG 2>&1
echo "xrdp rc=$?" >> $LOG

# 3. 温度/时间同步等按需
echo "=== boot done ==="
EOF
chmod 755 /usr/local/bin/wsl-boot.sh
echo "启动脚本已写"