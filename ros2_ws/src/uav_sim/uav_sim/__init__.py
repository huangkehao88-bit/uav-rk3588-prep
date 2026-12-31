"""SITL 仿真的三个 ROS2 节点。

职责划分刻意跟真机对齐：

| 节点 | 仿真里做什么 | 真机上换成 |
|---|---|---|
| `sitl_bridge` | pymavlink 连 SITL，把位置转成 `/uav/pose`，把 `/uav/cmd_vel` 转成 MAVLink 速度指令 | mavros / mavsdk |
| `ground_camera` | 用一张图铺成地面、按位姿渲染俯视画面 | 相机驱动 + 图传 |
| `visual_servo` | 检测框 → 地面坐标 → 速度指令 | 同一份代码，不用改 |

这样「算法侧」的节点在仿真和真机上是同一份，切环境只换两头。
"""
