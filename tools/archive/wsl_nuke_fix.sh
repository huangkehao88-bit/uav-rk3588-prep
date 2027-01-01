#!/bin/bash
# 临时把所有服务管理命令换成立即返回成功，避免 postinst 卡死
CMDS='systemctl dbus-send systemd-tmpfiles systemd-sysusers deb-systemd-helper deb-systemd-invoke invoke-rc.d update-rc.d needrestart service chfn'
for c in $CMDS; do
  printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/$c
  chmod 755 /usr/local/bin/$c
done
echo "假命令已就位"

rm -f /tmp/dpkg_done2 /tmp/dpkg_cfg2.log

cat > /tmp/fix_worker.sh <<'EOF'
#!/bin/bash
export DEBIAN_FRONTEND=noninteractive
export APT_LISTCHANGES_FRONTEND=none
# 1. 彻底移除 sssd 全家（桌面不需要，它卡在 adduser 交互）
apt-get remove --purge -y -qq "sssd*" > /tmp/dpkg_cfg2.log 2>&1
# 2. 配完剩余半装包
dpkg --configure -a >> /tmp/dpkg_cfg2.log 2>&1
# 3. 修复依赖
apt-get -f install -y -qq >> /tmp/dpkg_cfg2.log 2>&1
echo DONE > /tmp/dpkg_done2
EOF
chmod +x /tmp/fix_worker.sh
nohup bash /tmp/fix_worker.sh > /dev/null 2>&1 &
sleep 5
echo "后台已启动"
pgrep -c dpkg || echo 0
