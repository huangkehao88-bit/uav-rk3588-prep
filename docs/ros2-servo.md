# ROS2 多节点仿真：检测 → 决策 → 控制全链路

步骤 4 那条闭环是一条 `python` 脚本从头写到尾：自己连飞控、自己渲染画面、自己算方向、自己发指令。
能证明算法对，但**不能上真机**——真机上相机不是你的、飞控不是你的、日志也不该混在控制器里。

这一步把它拆成 4 个 ROS2 节点，每个节点只干一件事，接口全是标准消息类型。
拆完之后，**换掉哪个节点就等于换了哪个硬件**，其余代码一行不改。

## 节点与话题

```
                 ┌──────────────────┐
   MAVLink ─────▶│  sitl_bridge     │──/uav/pose──────┬──────────────┐
   (tcp 5760)    │  pymavlink↔ROS2  │──/uav/status    │              │
                 │  状态机: EKF→ARM │◀─/uav/cmd_vel───┼──────────┐   │
                 │       →TAKEOFF   │                 │          │   │
                 │       →FLYING    │                 │          │   │
                 └──────────────────┘                 ▼          │   │
                 ┌──────────────────┐        ┌────────────────┐  │   │
                 │  ground_camera   │───────▶│  visual_servo  │──┘   │
                 │  地面纹理+俯视   │/camera/│  像素→地面坐标 │      │
                 │  渲染 640×640    │image_raw│  多目标关联    │      │
                 │                  │/camera/│  逐个巡访      │      │
                 │                  │frame_pose               │      │
                 └──────────────────┘        └────────────────┘      │
                        │                            │               │
                        │                     /uav/targets           │
                        │                     /uav/target            │
                        ▼                            ▼               ▼
                 ┌──────────────────────────────────────────────┐
                 │  detector_node (uav_detector 包, 已有)        │
                 │  ONNX / RKNN 双后端 → /detections             │
                 └──────────────────────────────────────────────┘
                                             │
                                    ┌────────▼─────────┐
                                    │  patrol_logger   │
                                    │  轨迹+目标落盘   │
                                    └──────────────────┘
```

| 话题 | 类型 | 谁发 | 谁收 | 含义 |
|---|---|---|---|---|
| `/uav/pose` | `PoseStamped` | sitl_bridge | camera / servo / logger | x=北 y=东 z=相对高度（m） |
| `/uav/status` | `String` | sitl_bridge | 人看 | 飞控原始状态文本 |
| `/uav/cmd_vel` | `Twist` | visual_servo | sitl_bridge | linear.x=北向速度, linear.y=东向速度 |
| `/camera/image_raw` | `Image` bgr8 | ground_camera | detector_node | 640×640 合成俯视图 |
| `/camera/info` | `CameraInfo` | ground_camera | 未来标定用 | f=(size/2)/tan(FOV/2) |
| `/camera/frame_pose` | `PoseStamped` | ground_camera | visual_servo | **渲染这一帧时的飞机位姿** |
| `/detections` | `Detection2DArray` | detector_node | servo / logger | 框 + 类别 + 分数 |
| `/uav/targets` | `PoseArray` | visual_servo | logger | 目标地面坐标，z 存类别 id |
| `/uav/target` | `PointStamped` | visual_servo | logger | 当前正在追的那个 |

设计上刻意做的两个选择：

- **相机和检测解耦**：`detector_node` 不知道自己在仿真里，它只认 `sensor_msgs/Image`。
  板子到了把 `ground_camera` 换成 `v4l2_camera`（真 USB 相机），下游零改动。
- **控制器不发位置指令，只发速度**：`SET_POSITION_TARGET_LOCAL_NED` 让飞控自己规划，出了事分不清是谁的问题；
  速度指令下，一条轨迹就是我算出来的，可复现、可解释。

## 一键跑

```bash
# 终端 A：SITL（必须 tmux 守护，setsid nohup 会被 SSH 会话收走）
tmux new-session -d -s sitl "cd ~/Projects/ardupilot && exec ./build/sitl/bin/arducopter \
  -w -I0 --model quad --speedup 1 --defaults Tools/autotest/default_params/copter.parm \
  > /tmp/sitl.log 2>&1"

# 终端 B：四个节点
cd ~/uav-rk3588-prep && source /opt/ros/humble/setup.bash && source ros2_ws/install/setup.bash
ros2 launch uav_sim sitl_demo.launch.py \
    texture:=$HOME/Projects/smoke_rknn/bus.jpg \
    model_path:=$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx \
    alt:=20.0 conf:=0.5 target_class:=bus,person
```

`target_class` 留空 = 不限类别；写 `bus,person` = 只追这两类。
产物在 `/tmp/servo_ros/`：`patrol_track.png`（轨迹画在纹理上）、`patrol_summary.json`。

## 怎么看界面（不要只看日志）

4 个节点都是无头进程，`ros2 launch` 之后终端只会刷文字。要"看见"在飞什么，得自己开窗：

```bash
# 桌面会话里（注意必须 source 环境，且要用桌面自己的 DISPLAY）
export DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
source /opt/ros/humble/setup.bash
/opt/ros/humble/lib/rqt_image_view/rqt_image_view /detections/image &
```

两个窗口就够：

| 窗口 | 命令 | 看什么 |
|---|---|---|
| 检测画面 | `rqt_image_view /detections/image` | 相机渲染图 + 绿框，框跟着飞机移动 |
| 伺服日志 | `tail -f /tmp/sim.log \| grep visual_servo` | 机位、目标列表、`✓` 标记、完成提示 |

![运行界面](assets/ros2_run.png)

上图是同一时刻的两块：左边是 `巡检日志` 终端，把整个过程按时间摊开——
`✓ 到达 #1 bus（累计 1 个）` → `到达 19.5 m，进入 FLYING` → `✓ 到达 #2 person` → `✓ 到达 #4 person`
→ `=== 巡检完成：3 个目标全部到达，悬停待命 ===`；
右边是 `rqt_image_view` 订 `/detections/image`，绿框是 YOLO 输出（person 0.84 / person 0.89 / bus 0.55）。

一个细节：日志里 `到达 19.5 m` 出现在"已达 #1 bus"之后，这**不是顺序错了**——
起飞爬升到 8 m 以上就开始处理检测，第一个目标在爬升过程中就被算进去了，
`FLYING` 是爬升到设定高度那一刻才打。看日志时别被时间戳顺序骗了。

**踩过的坑**（省得你重踩）：

- `rqt_image_view` 直接敲命令会 `No such file or directory`——它不在 `PATH` 里，要么 `ros2 run rqt_image_view rqt_image_view`，要么写全路径。
- 从 SSH 里 `nohup`/`setsid` 起的 GUI 进程会被会话收走（和 SITL 一个毛病）；要么走桌面 `gnome-terminal`，要么保持 SSH 前台连接。
- 不 `source /opt/ros/humble/setup.bash` 会报 `ModuleNotFoundError: No module named 'rqt_gui'`——这是最容易误解成"没装"的错。
- 相机话题用 `sensor_data`（BEST_EFFORT）发布，自己写订阅端不跟着降 QoS 会一条也收不到（`offline incompatible QoS ... RELIABILITY`）。
- 虚拟机里别同时挂 `ros2 bag play`：bag 也在发 `/camera/image_raw`，会和 `ground_camera` 抢同一话题，画面变成 bag 里的图，看起来像"纹理读错了"。

纯脚本版本：`examples/snap_servo.py` 每 2 s 存一张带框的画面，收敛后拼成 2×2 关键帧：

![关键帧](assets/ros2_keyframes.png)

## 实测结果

同一套代码跑 `target_class:=bus,person`、`alt:=20`、`conf:=0.5`：

| 指标 | 值 |
|---|---|
| 起飞到 19.4 m 进入 FLYING | ~8 s |
| 识别并确认的目标 | 3 个（bus ×1、person ×2） |
| 全部巡访完成耗时 | 约 10 s（三个目标依次到达） |
| 路径长度 / 轨迹点 | 9.84 m / 94 点（同配置重复跑稳定在 9.8–10.0 m；不限制类别时会到 21 m，因为多了误检目标要跑过去） |
| 终点 | (−4.2, −9.2)，与最后一个目标偏差 < 0.5 m |
| 收工行为 | 打一条「巡检完成：3 个目标全部到达，悬停待命」后悬停 |

![多目标巡检轨迹](assets/ros2_patrol.png)

轨迹画在 bus.jpg 铺成的地面上：绿点=起点 (0,0)，红线=飞行路径，黄圈+类名=识别到的目标，
洋红星标=巡检完成瞬间正在追的目标。肉眼可见红线基本是直线折线而不是锯齿——这是下面第 1 个坑修掉之后的差别。

## 五个坑（都是这一步才暴露的）

### 坑 1：用「最新位姿」反算像素 → 世界坐标，坐标会跟着飞机一起漂

现象：同一个目标每次上报的世界坐标都不一样，飞机越飞目标越"远"，轨迹画出来是锯齿。

原因：画面是 `ground_camera` 在某一时刻按**那一刻的飞机位置**裁出来的。
`visual_servo` 收到这张图时读到的是 `/uav/pose` 的**最新值**，两者差了一个链路延迟。
渲染 15 Hz、检测 17 FPS、控制 10 Hz 三个不同步的时钟叠在一起，误差就正负交替。

修法：`ground_camera` 把**渲染这一帧时用的位姿**单独发到 `/camera/frame_pose`，
`visual_servo` 反算时用这个而不是自己的 `pose`。改完目标世界坐标的标准差从 ~1 m 降到 ~0.3 m。

这条不是仿真特有的：真机上相机曝光时刻和飞控姿态时刻差 30–80 ms，跑快了同样会漂，正经做法是时间戳对齐。

### 坑 2：飞出纹理边界后，YOLO 在纯灰底上「检出」目标，飞机追着幻影跑到 40 m 外

现象：`#296 elephant @ (+45.2,+41.2)`，飞机已经冲到纹理（±12 m）外面，还在"发现新目标"。

原因：纹理只有 24 m 见方，飞出去之后 `ground_camera` 输出一整片 `(40,40,40)` 灰。
纯色图上 YOLO 会产生稳定、高置信度的误检（不是随机噪声，所以"连续 3 帧确认"也拦不住），
而误检的世界坐标 = 飞机当前位置 + 小偏移，于是飞机一路追着自己的影子飞。

修法：给 `visual_servo` 加 `max_range`（默认 11.0 m），超出任务区半径的检测直接丢弃。
真实系统里的对应物是**地理围栏**——这是它存在的意义之一。

### 坑 3：同一辆车被反复当成新目标，巡检永远走不完

现象：`#2 bus ✓` 之后又冒出 `#239 bus`、`#321 bus`，目标 id 一路涨到 300 多。

原因：20 m 高度、FOV 60° 时每像素 0.036 m。巴士框中心抖 30 px 就是 1.1 m，
原来的关联阈值 1.5 m 刚好在边上，一抖就断链。

修法三件套：

1. `match_dist` 放到 4.0 m（比目标自身尺寸小、比抖动大）；
2. 目标位置做一阶低通（`smooth=0.35`），抑制逐帧跳动；
3. 新目标要连续 `confirm_hits=3` 帧出现才承认——这一条同时挡掉了地毯花纹被认成 `dog`、沙发被认成 `couch` 这类单帧误检。

### 坑 4：飞机原地不动就被判「已到达」

现象：目标明明在 1.7 m 外，`✓ 到达` 直接打出来了。

原因：`tol=0.8 m` 只看当前这一帧的距离。目标位置抖一下、恰好落到圈内，就误判。

修法：加 `arrive_confirm=3`，要连续 3 个控制周期都在圈内才算到，中间出圈就清零。

### 坑 5：`tmux kill-session` 杀了会话，节点变孤儿继续发 `/detections`

现象：改完代码重新 launch，新老两个 `detector_node` 同时在发，日志里框数翻倍，`pkill` 也杀不干净。

修法：`pkill -9 arducopter; tmux kill-server`，或者干脆 `ros2 node list` 确认没残留再起。
这是 `docs/rk3588-deploy-traps.md` 坑 10 的同一个病。

### 坑 6：两个 `patrol_logger` 交替写同一个目录，图里的数字和 JSON 对不上

现象：`patrol_summary.json` 写的是 `94 点 / 3 目标`，但同一时刻的 `patrol_track.png` 底部却印着
`pts=272 targets=7`——图和数据是两个不同进程写的，谁都"对"，但放在一起就是错的。
更坑的是这种错会被直接推到 GitHub 的 README 里，读者看到图文矛盾。

原因：上一轮 `ros2 launch` 的子进程在 `tmux kill-server` 之后变成孤儿继续跑（launch 死了，节点没死），
新一轮又起了一个 `patrol_logger`，两个进程都往 `/tmp/servo_ros/` 每 5 秒写一次，最后写入者决定文件内容。

修法（这条要养成习惯）：

1. 起新一轮之前先 `pgrep -c -f patrol_logger`，不是 0/1 就先清；
2. 或者每次给不同的 `out_dir`（`out_dir:=/tmp/servo_ros_$(date +%H%M)`），从根上避免互相覆盖；
3. **取结果时图和 JSON 必须同一秒**——`ls -l --time-style=+%H:%M:%S` 对一下时间戳，
   然后核对图底部印的 `pts= / targets=` 与 JSON 里的 `n_points / n_targets` 是否一致，不一致就是又有两个进程在写。

我这一轮就是踩了这个：推上去的图是旧的 272 点版本，正文写的是新的 94 点，被当场指出来。

## 能证明什么 / 不能证明什么

**能证明**：多节点拆分合理、话题设计够用、多目标关联与巡访逻辑在噪声检测下能收敛、
检测→决策→控制这条链路的时延量级（端到端 120–175 ms）能被接受。

> 这里的 120–175 ms 比 `results.md` 里 bag 回放的 38–76 ms 大，**不是矛盾**：这一轮四个节点全跑，
> 还开了 `annotate_topic`（每帧 0.92 MB 的带框图也走一遍 loopback），SITL 那边还有 10 Hz 的步进。
> 两个数字量的不是同一件事，别混着引用。

**不能证明**：真机上的图像抖动模式完全不同（真实相机有运动模糊、滚动快门、光照变化），
`match_dist` / `confirm_hits` 这些阈值必然要重调；SITL 的飞控动力学是理想化的，
真机 1 m/s 以上的横移会明显超调。所以上板第一件事不是跑这套参数，是**重新测一遍阈值**。

## 从仿真迁到真机，改哪几行

| 现在 | 真机换成 | 要改什么 |
|---|---|---|
| `ground_camera` 渲染纹理 | `v4l2_camera` / `gscam` 拉真实相机 | 配内参、`camera_info` |
| `sitl_bridge` 连 tcp:5760 | `mavros` 连 `/dev/ttyUSB0` | 用 mavros 的 `/mavros/setpoint_velocity/cmd_vel` |
| 地面纹理坐标 = 世界坐标 | 相机外参 + 高度 + 姿态 | 反算公式加旋转矩阵（现在是垂直俯视假设） |
| `max_range=11` | 地理围栏参数 | 换真实任务区 |
| `detector_node` + ONNX | 同节点 + INT8 RKNN | 只改 `backend:=rknn` 和 `model_path` |

