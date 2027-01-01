#!/bin/bash
set -x
export DEBIAN_FRONTEND=noninteractive
echo "=== 1. 装编译依赖 ==="
apt-get install -y -qq git python3-dev python3-pip python3-venv \
  libtool libxml2-dev libxslt1-dev zlib1g-dev g++ make > /tmp/sitl_dep.log 2>&1
echo "依赖装完 rc=$?"
echo ""
echo "=== 2. clone ArduPilot（depth 1）==="
mkdir -p /opt/ardupilot-src
cd /opt/ardupilot-src
if [ ! -d ardupilot ]; then
  git clone --depth 1 https://github.com/ArduPilot/ardupilot.git ardupilot 2>&1 | tail -5
fi
cd ardupilot
echo "HEAD: $(git rev-parse --short HEAD)"
echo ""
echo "=== 3. Python 依赖 ==="
pip3 install --quiet --break-system-packages pymavlink MAVProxy empy==3.3.4 future lxml > /tmp/sitl_pip.log 2>&1
echo "pip rc=$?"
python3 -c "import pymavlink; print('pymavlink', pymavlink.__version__)"
which mavproxy.py || which MAVProxy || ls /usr/local/bin/mav* 2>/dev/null
echo ""
echo "=== 4. configure SITL ==="
./waf configure --board sitl 2>&1 | tail -15
echo ""
echo "=== 5. 编译 ArduCopter（这一步最久）==="
time ./waf copter 2>&1 | tail -25
echo ""
echo "=== 6. 结果 ==="
ls -lh build/sitl/bin/ 2>/dev/null