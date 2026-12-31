# ROS2 里做无人机视觉节点

目标不是学会 ROS2 全家桶，而是**会用 ROS2 把「相机 → 检测 → 结果」这条链串起来，并且能测延迟**。
无人机视觉在工程上就是这件事的重复实现。

## 1. 节点怎么切

```
┌─────────────┐  sensor_msgs/Image   ┌──────────────┐  Detection2DArray  ┌────────────┐
│ camera_node │ ───────────────────► │ detector_node│ ─────────────────► │ tracker /  │
│ (真机/USB/  │  (或 CompressedImage)│ (YOLO+RKNN)  │                    │ 控制节点   │
│  bag 回放)  │                      │              │                    │            │
└─────────────┘                      └──────────────┘                    └────────────┘
```

三个节点，边界清晰，每个都能单独测：

- **camera_node**：真机用 `v4l2_camera` 或 `usb_cam`；VM 阶段用 `ros2 bag play` 回放，或读视频文件模拟。
- **detector_node**：订阅图像，跑模型，发布检测框 + 类别 + 置信度 + **每帧耗时**（这点很重要，后面调优全靠它）。
- **tracker_node**：最简单的 IoU 匹配 + 卡尔曼（`BYTETracker` 或自己写 20 行），输出目标 ID 与速度。

## 2. 工程要点（踩过才知道的）

| 问题 | 做法 |
|---|---|
| 图像消息拷贝开销大 | 用 `image_transport` 的 `raw` + 零拷贝（`rclcpp` intra-process），或直接传 `CompressedImage`（JPEG 省带宽但费 CPU） |
| 消息类型不确定 | 先统一用 `sensor_msgs/msg/Image`（`encoding: bgr8`），别一上来用自定义类型 |
| QoS 不匹配收不到数据 | 图像话题用 `SensorDataQoS()`（best_effort），订阅端也要一致 |
| 延迟测不准 | 在消息 header 里塞 `stamp`，检测完打「检出时刻 − stamp」，这才是端到端（不含传输） |
| 节点崩了没人管 | launch 文件里设 `respawn=True`, `respawn_delay=2.0` |
| 想在 VM 里跑又没相机 | `ros2 bag record` 一段公开数据集，之后 `ros2 bag play --rate 1.0` 反复用 |

## 3. 最小可跑顺序

```bash
# ① 工作空间
mkdir -p ~/uav_ws/src && cd ~/uav_ws
colcon build && source install/setup.bash

# ② 装相机驱动 + 图像工具（真机才需要）
sudo apt install ros-humble-v4l2-camera ros-humble-image-transport ros-humble-cv-bridge

# ③ 建包（python 版够用，先用 examples/ros2_detector_node.py 当模板）
cd src && ros2 pkg create --build-type ament_python detector --dependencies rclpy sensor_msgs
# 把 examples/ros2_detector_node.py 拷进 detector/detector/，在 setup.py 里注册入口点

# ④ 跑起来（VM 阶段先用 bag 喂数据）
ros2 run detector detector_node --ros-args -p model_path:=/home/<user>/model.rknn
ros2 topic hz /detections
ros2 topic echo /detections --once
```

## 4. SITL（软件在环仿真）要不要做

**建议做，但排在最后一周，且明确它的作用：验证「检测→控制」的逻辑，不验证视觉性能。**

- **PX4 SITL + Gazebo**：生态最全，`40-sitl.sh` 走这条路。缺点：吃内存（8 GB 的 VM 会卡），
  Gazebo 在 VMware 里要开 3D 加速。
- **ArduPilot SITL**：更轻，`sim_vehicle.py` 纯 Python，不需要 Gazebo（配 `--map` 也能飞），
  适合只想验证 MAVLink 链路的情况。
- **两种都用 MAVROS / MAVSDK 接**：拿到 `/mavros/local_position/pose` 和 `/camera/image_raw` 就够了。

VM 里资源紧张时的替代方案：**跳过 SITL，用「离线视频 + 假位姿」把控制逻辑跑通**。
逻辑对不对和有没有物理引擎没关系，等板子和飞机到了再上 SITL 补课。

## 5. 该测的三个延迟（面试常问）

| 指标 | 定义 | 典型值（1080p，YOLO11n，RK3588） |
|---|---|---|
| 推理延迟 | `rknn.inference()` 单次 | 10–15 ms（int8，640×640） |
| 处理延迟 | 取到图像 → 出检测框（含 resize + 后处理） | 25–40 ms |
| 端到端延迟 | 相机曝光 → 控制指令发出 | 60–120 ms（含传输与调度） |

只看第一个数会严重高估系统性能。报告里三个都要有，并说清「测的是哪一个」。

## 6. 与 RK3588 的组合方式

板子既做「视觉」又做「飞控」不现实（实时性没保障），标准做法是：

```
飞控（PX4/ArduPilot，跑在 STM32 上）  ←UART/MAVLink→  RK3588（视觉 + 决策）
```

所以 ROS2 节点跑在 RK3588 上，通过 `/dev/ttyS*` 或 USB 转串口与飞控通信。
VM 阶段用 `mavros` 连 SITL 的 UDP 端口，把这条链路先跑通，板子到了只换设备名。
