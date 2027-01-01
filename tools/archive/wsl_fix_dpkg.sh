#!/bin/bash
# 临时放假 systemctl：让所有 postinst 里的 systemctl 调用立即返回成功，避免卡死
printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/systemctl
chmod 755 /usr/local/bin/systemctl
echo '假 systemctl 就位：' && which -a systemctl
echo '=== 开始配置 256 个半装包 ==='
export DEBIAN_FRONTEND=noninteractive
dpkg --configure -a 2>&1 | tail -25
echo '=== dpkg 配置结束 ==='
rm -f /usr/local/bin/systemctl
echo '已恢复真 systemctl'
echo '=== 剩余未配置包数 ==='
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
