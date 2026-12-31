# RK3588 部署 YOLO 的五个坑（都在这台机器上实际踩过）

记录日期：2026-12-31。环境：Ubuntu 22.04 虚拟机 + rknn-toolkit2 2.5.0 + ultralytics 8.4.268 + torch 2.4.0+cpu。

这四条的共同特点是：**每一步都会「看起来成功」**——转换不报错、余弦相似度 0.999、ROS2 里话题也在发，但结果是错的或没框。所以每一项都配了能把它抓出来的检查手段。

---

## 坑 1：YOLO11 的 attention 让 toolkit 优化器崩掉

**现象**：`rknn.build()` 直接抛异常，转不出模型：

```
File "rknn/api/rules/conv.py", line 4860, in _p_seperate_conv_rs_split
IndexError: list index out of range
```

跳过 conv 规则后又换一处崩：

```
File "rknn/api/rules/matmul.py", line 1539,
  in _p_fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa
IndexError: list index out of range
```

**原因**：YOLO11 的 C2PSA 里带 attention（MatMul + Softmax 模式），toolkit 2.5.0 想把它们融合成 SDPA，规则实现有越界 bug；`optimization_level` 调到 0 也绕不过（融合规则独立于优化等级）。YOLOv8 没有这个块，所以网上教程很少提。

**解法**：跳过这两条规则。工具自己会提示第一条，第二条要自己找（规则名在编译好的 `.so` 里，用 `strings` 捞）：

```python
rknn.config(..., disable_rules=['seperate_conv_rs_split',
                                'fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa'])
```

**检查手段**：`build()` 返回 0 且 `export_rknn` 出文件。已固化进 `examples/onnx2rknn.py --disable-rules` 和 `scripts/50-yolo-to-rknn.sh`。

---

## 坑 2：框坐标和类别分数共用一个量化 scale → 分数全归零

这是最有欺骗性的一个。

**现象**：

- 转换成功，模型 4.76 MB
- 与 onnxruntime fp32 的余弦相似度 **0.9992**（看着完美）
- 但检测结果 **一个框都没有**

诊断输出（同一张图）：

```
fp32: 框坐标列均值 194.72 | 类分数最大 0.939 | >0.35 的锚点 42 个
INT8: 框坐标列均值 195.64 | 类分数最大 0.000 | >0.35 的锚点  0 个
```

框坐标完全对得上，**类别分数整列变成 0**。

**原因**：ultralytics 导出的 YOLO 只有一个输出张量 `(1, 84, 8400)`，前 4 通道是框坐标（0~640），后 80 通道是类别分数（0~1）。RKNN 的 INT8 量化是**逐张量一个 scale**，混在一起时 scale 被框坐标拉到约 `640/255 ≈ 2.5`，而 0~1 的分数除下来全部落在同一个整数格子里 → 量化成 0。

**解法**：把输出拆成两个张量，各算各的 scale。`examples/split_yolo_head.py` 在 ONNX 里插一个 `Split`（axis=1，`[4, 80]`），拆完再转。rknn_model_zoo 的 YOLOv8 demo 也是拆开导出的，属于标准做法。

**检查手段**：**不要只看余弦**。余弦被大数值通道（框坐标）主导，分数全丢也能有 0.999。必须落到框层面比：`examples/onnx2rknn.py --det-compare`。

---

## 坑 3：INT8 把边缘框的分数压低，贴阈值的框掉光

**现象**：拆输出后框回来了，但仍有漏。6 张图 fp32 18 框 vs INT8 14 框（IoU 0.918）。

**消融结论**（同一批图、同一套后处理）：

| 配置 | fp32 框 | INT8/fp16 框 | 匹配 | 召回保持 | IoU |
|---|---|---|---|---|---|
| 不量化（fp16 权重） | 18 | 18 | 18 | **100%** | 0.995+ |
| INT8，calib 22 张 | 18 | 14 | 13 | 72.2% | 0.918 |
| INT8，calib 128 张（coco128） | 18 | 14 | 13 | 72.2% | 0.918 |
| INT8，阈值降到 0.25 | 22 | 19 | 17 | 77.3% | 0.905 |

三条结论：

1. **损失 100% 来自量化**，不是预处理或后处理写错（fp16 完全一致）；
2. **扩校准集没用**（22 张 → 128 张数字完全不变），掉的是分数正好贴在阈值上的框；
3. 平均分数偏移只有 **-0.013**，所以不是「分数崩了」，是「本来就是 0.36 的框掉到 0.34」。

**解法（按优先级）**：

1. 板端把 conf 阈值下调到 0.25 再评估——先确认掉的是边角目标而不是主要目标；
2. 对精度敏感的任务，检测头单独用 fp16（混合精度），主干走 INT8；
3. 校准集换成**真实无人机视角**图（现在用的是 COCO 地面视角，域不匹配）。

**检查手段**：`--det-compare` 会同时跑 0.35 / 0.25 两档并打分数偏移，据此区分「框算错」和「分数被压」。

---

## 坑 4：ROS2 大图像消息走 reliable QoS，10 Hz 掉到 3 Hz

**现象**：图像源设 10 Hz，`ros2 topic hz /camera/image_raw` 只有 3.4 Hz，检测节点日志显示「28 帧 / 5 秒」。

**原因**：单帧 BGR 约 0.9 MB（640×481×3），发布端用默认 reliable QoS，UDP 分片 + 重传把带宽吃满；这台虚拟机 loopback 实测只有约 3 MB/s 有效吞吐。检测端订阅本来用的就是 `qos_profile_sensor_data`（best effort）。

**解法**：发布端也用 `qos_profile_sensor_data`，并把图片解码结果缓存（循环播放不重复读盘）。改完 `/detections` 到 5.7 Hz。

**上板前后要注意**：真机 1080p@30fps 是 6 MB/帧、180 MB/s，靠裸 `sensor_msgs/Image` 一定不够。板端要么用 `image_transport` 的 compressed 插件（JPEG 后约 50 KB），要么走 Fast DDS 共享内存（zero-copy），要么在相机侧直接降分辨率。这条不影响现在，但直接决定上板后的帧率天花板。

---

## 附：还有两个「骨架自带」的 bug（已修）

原 `examples/ros2_detector_node.py` 里：

1. **NMS 写死 `k.cls == 0`**：只对行人一类做抑制，别的类重叠框会全留着；
2. **预处理用直接 `resize` 而非 letterbox**：非 1:1 画面被拉抻，框在缩放那一步就偏了。

修完后与 ultralytics 官方 predict 逐框对拍：bus.jpg 5/5、zidane.jpg 3/3，IoU 均值 0.970 / 0.986（差异来自 letterbox 取整，属正常）。

---

## 坑 5：colcon 构建用的 python ≠ 运行时用的 python，节点起不来

**现象**：`colcon build` 成功、`ros2 node list` 里节点名出现了一下又消失，日志里是

```
File ".../core.py", line 58, in __init__
    import onnxruntime as ort
ModuleNotFoundError: No module named 'onnxruntime'
```

**根因**：ament_python 的 console script 在**构建那一刻**把解释器路径写死进 shebang（实测无论构建时有没有
activate venv，都写成了 `#!/usr/bin/python3`）。转换阶段 onnxruntime 装在 `~/venvs/rknn` 里，
而节点运行时用的是系统 python3，自然 import 不到。RKNN 侧同理：`rknnlite` 只在 venv 里，板上节点就起不来。

**修法**：把「运行时依赖」和「转换/训练依赖」彻底分开管理。

| 用途 | python 环境 | 装什么 |
|---|---|---|
| 运行节点（VM 和板子一致） | **系统 python3** | onnxruntime（VM）、rknn_toolkit_lite2（板）、opencv |
| 转换 / 量化 / 训练 | venv（`yolo`、`rknn`） | ultralytics、torch、rknn-toolkit2 |

```bash
sudo pip3 install onnxruntime==1.18.1    # VM 上让系统 python 能跑 onnx 后端
cd ros2_ws && colcon build --packages-select uav_detector   # 不用 activate 任何 venv
head -1 install/uav_detector/lib/uav_detector/detector_node  # 确认 shebang
```

**检查手段**：节点起不来先看两处——`head -1` 那个 console script 的 shebang，以及
`/usr/bin/python3 -c "import onnxruntime"`（或 `rknnlite`）是否成功。这两个都过，再去看模型路径。

---

## 一页速查

| 症状 | 先查什么 | 修法 |
|---|---|---|
| build 抛 IndexError | 是不是 YOLO11/C2PSA | `disable_rules` 跳过两条融合规则 |
| 余弦 0.999 但没框 | 类别分数通道是否全 0 | 拆输出头，框/分数分开量化 |
| 掉少量框 | 分数是不是贴阈值 | 阈值下调 / 检测头 fp16 / 换域内校准集 |
| 话题频率上不去 | 单帧字节数 × 帧率 | best-effort QoS、compressed、共享内存 |
| 节点起来就挂、import 报错 | console script 的 shebang 指向哪个 python | 运行时依赖装进系统 python，重 build |
