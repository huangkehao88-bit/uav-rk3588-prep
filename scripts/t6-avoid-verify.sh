#!/bin/bash
# 避让验证：起 SITL -> 开两个窗口（launch 日志 / rqt 带框画面）-> 等飞完 -> 收集结果。
#
#   bash scripts/t6-avoid-verify.sh on  true     # 开避让
#   bash scripts/t6-avoid-verify.sh off false    # 关避让（对照，会直线穿障）
#
# 每轮都重启 SITL：上一轮飞完飞机停在空中，不重启的话下一轮"起飞"直接从上一次的位置
# 接着飞，轨迹完全不可复现（见 docs/sitl-setup.md 坑 4）。
#
# 窗口是给人看的，脚本自己不截图；截完图再 kill -INT 那个 gnome-terminal 里的 launch。
set -u
TAG=${1:-on}
AVOID=${2:-true}
OBS=${OBS:-"0,-3.0,1.5"}
# 固定目标：障碍在 (0,-3.0) r=1.5，目标放在正后方 (0,-6.0)，直线必然穿圆心。
# 不给固定目标时用的是 YOLO 反算结果，同一张图每轮能差 3–8 m，避让验证会被噪声淹没。
FIX=${FIX:-"0,-6.0"}
OUT=/tmp/avoid_$TAG
LOG=/tmp/launch_$TAG.log
export DISPLAY=:0
export XAUTHORITY=/home/hkh/.Xauthority
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus

mkdir -p "$OUT"
: > "$LOG"

echo "=== 1) 重启 SITL（tag=$TAG avoid=$AVOID 障碍=$OBS）==="
pkill -9 arducopter 2>/dev/null
tmux kill-session -t sitl 2>/dev/null
sleep 1
tmux new-session -d -s sitl "cd ~/Projects/ardupilot && exec ./build/sitl/bin/arducopter \
  -w -I0 --model quad --speedup 1 --defaults Tools/autotest/default_params/copter.parm \
  > /tmp/sitl_$TAG.log 2>&1"
for i in $(seq 1 40); do
    ss -ltn 2>/dev/null | grep -q ':5760' && break
    sleep 1
done
ss -ltn 2>/dev/null | grep -q ':5760' && echo "SITL 已监听 5760（等了 ${i}s）" \
    || { echo "SITL 没起来，看 /tmp/sitl_$TAG.log"; exit 1; }
sleep 3

echo "=== 2) 开窗口跑 launch ==="
cat > /tmp/run_launch_$TAG.sh <<EOF
#!/bin/bash
source /opt/ros/humble/setup.bash
source /home/hkh/uav-rk3588-prep/ros2_ws/install/setup.bash
ros2 launch uav_sim sitl_demo.launch.py obstacles:=$OBS avoid:=$AVOID fixed_target:=$FIX out_dir:=$OUT 2>&1 | tee $LOG
EOF
chmod +x "/tmp/run_launch_$TAG.sh"
nohup gnome-terminal --title="uav avoid=$TAG" --geometry=150x40 \
    -- bash -c "bash /tmp/run_launch_$TAG.sh; exec bash" >/dev/null 2>&1 &
sleep 8
nohup gnome-terminal --title="rqt detections" --geometry=80x30 \
    -- bash -c "source /opt/ros/humble/setup.bash; \
      source /home/hkh/uav-rk3588-prep/ros2_ws/install/setup.bash; \
      ros2 run rqt_image_view rqt_image_view /detections/image; exec bash" >/dev/null 2>&1 &
echo "两个窗口已开，日志写到 $LOG，结果目录 $OUT"
echo "现在去截图；跑完后 kill -INT launch 并执行 scripts/t6-avoid-collect.sh $TAG"
