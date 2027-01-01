#!/bin/bash
# 确保假 systemctl 在
printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/systemctl
chmod 755 /usr/local/bin/systemctl
rm -f /tmp/dpkg_done /tmp/dpkg_cfg.log
export DEBIAN_FRONTEND=noninteractive
nohup bash -c 'dpkg --configure -a > /tmp/dpkg_cfg.log 2>&1; echo DONE > /tmp/dpkg_done' > /dev/null 2>&1 &
sleep 3
echo "已在后台启动，当前进度："
tail -3 /tmp/dpkg_cfg.log 2>/dev/null
pgrep -c dpkg