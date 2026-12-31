# ArduPilot SITL 在这台 8 GB 虚拟机上跑通的全过程

记录日期：2026-12-31。环境：Ubuntu 22.04 + 7 GB 内存 + 8 vCPU，无 GPU。
目标：不装 Gazebo（8 GB 一开就换页），用 ArduPilot 自带 SITL 起一个能飞的四旋翼，
把「YOLO 检测 → 目标定位 → 速度指令 → 无人机飞过去」的闭环跑通。

结论：**能跑，CPU 占用很低，全程不需要 Gazebo。**

---

## 一、编译：唯一卡点是 `libcanard`

之前在这一步卡了很久，现象是编译报：

```
modules/DroneCAN/libcanard/dsdlc_generated/include/uavcan.protocol.GetTransportStats_req.h:5:10:
fatal error: canard.h: No such file or directory
```

原因是 `modules/DroneCAN/libcanard` 只有个空的 `.git`（子模块没拉下来）。
注意 `./waf configure --board sitl --no-submodule-update` **会成功**，报错要等到编译阶段才出现，
所以「configure 过了」不代表能编。

**解法**：把 libcanard 拉下来（10 秒）

```bash
git clone --depth 1 https://github.com/dronecan/libcanard.git /tmp/libcanard
rsync -a --exclude=.git /tmp/libcanard/ ~/Projects/ardupilot/modules/DroneCAN/libcanard/
```

然后编译，8 核 6 并发约 **1 分 30 秒**：

```bash
cd ~/Projects/ardupilot && ./waf copter -j6
# 产物：build/sitl/bin/arducopter（6.2 MB）
```

不需要 arm-none-eabi 工具链（那是给真机板子交叉编译用的），SITL 就是本机可执行文件。

---

## 二、起 SITL：用 tmux，别用 nohup

`setsid nohup ... &` 在这个 SSH 会话里有两个问题：ssh 会一直等它（命令不返回），
或者会话结束时进程被收走。**用 tmux 最省心**，断开 SSH 也不影响：

```bash
tmux new-session -d -s sitl "cd ~/Projects/ardupilot && exec ./build/sitl/bin/arducopter \
  -w -I0 --model quad --speedup 1 --defaults Tools/autotest/default_params/copter.parm \
  > /tmp/sitl.log 2>&1"
```

`-w` 每次清 eeprom（实验之间状态干净），`-I0` 是第一实例（端口 5760/5762/…）。
起来后 `ss -ltn | grep 5760` 能看到监听，日志里是 `Waiting for connection ....`。

**TCP 5760 只接受一个客户端**：上一个脚本没退干净，下一个就会看到满屏 `EOF on TCP socket`。
换实例号（`-I1`）或者先 `pkill -9 arducopter`。

---

## 三、五个坑（都踩过）

### 坑 1：不请求数据流，SITL 只发 1 Hz 心跳

最坑的一个。连上之后收到 HEARTBEAT，但**位置消息一条都没有**，
表现是「起飞指令发了、飞控回 `Arming motors`、可高度永远是 0」，很容易误判成没起飞。

实测 8 秒内的消息统计：

```
{'HEARTBEAT': 8}      # 就这些，没有 GLOBAL_POSITION_INT
```

**解法**：连接后立刻请求流（ArduPilot 认这个老接口）：

```python
for sid, rate in ((MAV_DATA_STREAM_POSITION, 10),
                  (MAV_DATA_STREAM_EXTENDED_STATUS, 4),
                  (MAV_DATA_STREAM_EXTRA1, 10)):
    m.mav.request_data_stream_send(ts, tc, sid, rate, 1)
```

### 坑 2：EKF 没 ready 就 arm，会被连着拒 4 次

刚起 SITL 的 5 秒内 arm，飞控会依次吐：

```
Arm: Accels inconsistent / Arm: EKF attitude is bad / Arm: Compass 1 not healthy
Arm: AHRS: EKF3 not started
```

**解法**：等它自己报 `EKF3 IMU0 is using GPS` 再 arm，并且检查 `COMMAND_ACK.result == 0`，
不对就 2 秒退避重试。固定 `sleep(3)` 不可靠——机器忙的时候 EKF 收敛要 10 秒以上。

### 坑 3：合成俯视图「行方向」搞反，无人机一路朝反方向飞

把一张图铺成地面、相机垂直俯视时，**纹理第 0 行必须是最北**：

```python
v = (n_max - n) / res      # 对：n 越大（越北）→ 越靠上的行
v = (n - n_min) / res      # 错：画面上下颠倒
```

写错之后的现象很有迷惑性：检测、框、速度指令数值全都正常，
但「目标在画面下方」被算成「目标在南」，无人机越飞越远，几步后目标出画面。
**判据**：机位 `(n,e)` 和偏移 `(dn,de)` 应该同号收敛，方向相反就是这里错了。

### 坑 4：高度决定一切，5 m 高度看不全一辆巴士

相机俯视覆盖宽度 = `2·h·tan(FOV/2)`。FOV 60° 时：

| 高度 | 画面覆盖 | 一辆 10 m 巴士占画面 |
|---|---|---|
| 5 m | 5.8 m | 超出画面，只能看到局部 |
| 20 m | 23.1 m | 约 43%，接近真实航拍视角 |

所以做「航拍小目标」实验时高度别低于 15 m，否则测的其实是近景特写。

### 坑 5：SITL 停在空中，下一次实验的起点是上一次的终点

脚本只切 LOITER 不降落，无人机就悬在那儿。下一次「起飞」时它已经在 20 m，
循环瞬间判定「到达高度」，然后从上一轮的位置开始——上一次跑出来的轨迹会完全不可复现。

**解法**：每轮实验前重启 SITL（`pkill -9 arducopter` + tmux 重起），
或者在脚本开头判断 `relative_alt > 1` 就先 LAND 等落地。

---

## 四、复现命令

```bash
# 0) 起 SITL（tmux 守护）
tmux new-session -d -s sitl "cd ~/Projects/ardupilot && exec ./build/sitl/bin/arducopter \
  -w -I0 --model quad --speedup 1 --defaults Tools/autotest/default_params/copter.parm \
  > /tmp/sitl.log 2>&1"

# 1) 连通性 + 遥测（不依赖 MAVProxy / QGC）
python3 examples/sitl_probe.py --frames 8

# 2) 控制链路：GUIDED → arm → 起飞 5 m → 悬停
python3 examples/sitl_fly.py --alt 5

# 3) 视觉伺服闭环：合成俯视画面 → YOLO → 反算地面坐标 → 速度指令
python3 examples/sitl_vision_servo.py \
  --onnx ~/Projects/smoke_rknn/yolo11n_640_split.onnx \
  --texture ~/Projects/smoke_rknn/bus.jpg \
  --alt 20 --track-cls bus --offset 8,6 --out /tmp/servo
```

第 3 步产出 `servo_track.png`（轨迹画在地面纹理上）和 `servo_strip.png`（关键帧）。
实测：从 (0,0) 起飞，58 步、约 6 秒飞到目标上方 (9.8, 5.2)，偏移收敛到 ±0.4 m 内。

---

## 五、这套仿真能证明什么、不能证明什么

**能证明**：检测结果到控制指令的坐标变换、符号、单位是对的；
视觉伺服在闭环里能稳定收敛；整条 MAVLink 链路（GUIDED/arm/takeoff/position/velocity）通。

**不能证明**：
- **帧率**。合成画面渲染 + ONNX 推理在这台 CPU 上只有 ~12 FPS，板端数字要等 RK3588 实测。
- **真实相机**。没有镜头畸变、没有滚动快门、没有曝光问题——这些在真机上会直接影响框的位置精度。
- **真实动力学**。SITL 的速度响应近乎理想（指令下去立刻到位），真机有姿态环延迟和风扰，
  P 增益 `--kv` 在真机上要重调，否则会震荡。
