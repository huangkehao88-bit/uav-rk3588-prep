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

## 坑 6：倍速回放测出来的「端到端延迟」是假的

**现象**：`ros2 bag play --clock 100 --rate 10` 回放，检测节点报端到端 919–1269 ms，看着像整条链路很慢。
改成 `--rate 1` 同一段 bag，同一个节点报 38–76 ms。

**根因**：倍速回放时消息生产速度远超消费速度，帧在订阅队列里排队；`now - stamp` 把**排队时间**也算进了延迟。
另一处必须同时满足的条件是 `use_sim_time:=true`：bag 里存的是「录制那一刻」的绝对 stamp，回放时若用系统时间减它，
会得到几分钟的假延迟（仿真时钟和 bag 时间才是同一时基）。

**修法**：测延迟只用 1× 回放 + `--clock` + 节点 `use_sim_time:=true`。倍速只用来快速验证功能通不通。
脚本 `scripts/70-bag-replay.sh` 默认就是 `RATE=1`。

**检查手段**：如果端到端数字和单帧推理耗时对不上（比如端到端 38 ms 但推理 100 ms），先怀疑时基和排队，不要怀疑模型。

---

## 坑 7：多传一次 0.9 MB 的大图，帧率直接掉到 1/4

**现象**：节点同时发布 `/detections/image`（画好框的图），显示端订阅它，实测显示帧率只有 0.8 FPS；
把节点改成只发 `/detections`（几 KB 的框数组）、显示端订阅原始图自己画，帧率回到 3+ FPS。

**根因**：一帧 640×480 BGR = 0.9 MB，走 DDS 要序列化 + 反序列化一遍。这属于「看起来没成本」的开销：
代码里只是多一个 publish，实际是每帧多一次近 1 MB 的拷贝。板端更亏——NPU 省下的那几十毫秒会被这次拷贝吃回去。

**修法**：`launch` 的 `annotate_topic` 默认留空（不发布带框图），要看图再显式打开；
可视化端（`rqt_image_view` 或 `live_view`）订阅原始图 + 检测框自己合成。

**检查手段**：`ros2 topic bw /detections/image` 看带宽；帧率上不去先算「字节数 × 帧率」是否已超过链路能力。

---

## 坑 8：这个环境里 `cv2.imshow` 窗口会让进程无输出退出

**现象**：`python3 examples/live_view.py` 起得来、进程一度存在，随后无声退出，退出码 0，
`-X faulthandler` 也抓不到栈，日志文件是空的。同时 `cv2.namedWindow` 之后如果调
`cv2.moveWindow` / `cv2.resizeWindow`，进程会立刻死（X 错误不会被 Python 捕获）。

**定性**：Ubuntu 22.04 桌面（GNOME/mutter，X11）+ OpenCV 4.5.4 的 HighGUI 在这个组合下不稳定，
且失败方式极不友好（无栈、无日志）。**不是代码逻辑问题**。

**修法**：可视化换 `rqt_image_view`（ROS 官方 Qt 工具，`ros2 run rqt_image_view rqt_image_view /detections/image`），
`live_view.py` 保留但去掉 `moveWindow/resizeWindow`，窗口位置交给外部 `wmctrl`。

**检查手段**：任何「进程莫名消失且无日志」的 GUI 程序，先用 `cv2.imshow` 的最小例子（20 行）验证环境，
再回来怀疑业务代码。

---

## 坑 9：`set -u` 会让 ROS 2 的 `setup.bash` 直接失败

**现象**：脚本第一行 `set -euo pipefail`，`source /opt/ros/humble/setup.bash` 报
`AMENT_TRACE_SETUP_FILES: unbound variable`，脚本立刻退出。

**根因**：ROS 2 的 setup 脚本引用了若干「可能没定义」的变量（`AMENT_TRACE_SETUP_FILES` 等），
在 `nounset` 下属于错误。

**修法**：脚本里不要用 `set -u`，只留 `set -o pipefail`；或在 source 前后临时 `set +u` / `set -u`。
`scripts/70-bag-replay.sh`、`scripts/91-demo-bag.sh` 都是按这个规则写的。

---

## 一页速查

| 症状 | 先查什么 | 修法 |
|---|---|---|
| build 抛 IndexError | 是不是 YOLO11/C2PSA | `disable_rules` 跳过两条融合规则 |
| 余弦 0.999 但没框 | 类别分数通道是否全 0 | 拆输出头，框/分数分开量化 |
| 掉少量框 | 分数是不是贴阈值 | 阈值下调 / 检测头 fp16 / 换域内校准集 |
| 话题频率上不去 | 单帧字节数 × 帧率 | best-effort QoS、compressed、共享内存 |
| 节点起来就挂、import 报错 | console script 的 shebang 指向哪个 python | 运行时依赖装进系统 python，重 build |
| 端到端延迟大得离谱 | 回放倍速 / 有没有 use_sim_time | 1× 回放 + `--clock` + `use_sim_time:=true` |
| 显示端帧率只有 1/4 | 是否在传带框大图 | 只发框，显示端自己合成 |
| GUI 程序无日志消失 | 是不是 `cv2.imshow` | 换 `rqt_image_view` |
| 脚本 source ROS 就退出 | 有没有 `set -u` | 去掉 nounset |
| ONNX 比 ultralytics 还慢 | `intra_op_num_threads` 是不是等于核数 | 改成 8 + 开 `ORT_ENABLE_ALL` |


---

## 坑 10：基准测试时 ROS 节点还在后台跑，且 `respawn=True` 让 `pkill` 杀不死

**现象**：同一个模型两次测出来差 27%（"拆 DFL 变慢了"）和差 18%（"拆 DFL 变快了"），方向都反了。

**原因**：步骤 3 演示用的 `detector_node` 还在跑，占 83%~111% CPU。`pkill detector_node` 之后
launch 里的 `respawn=True, respawn_delay=2.0` 会在 2 秒内把它拉回来——你以为杀掉了，其实只杀掉了 2 秒。

**解法**：先杀 launch 本体，再确认干净，然后才开测：

```bash
pkill -9 -f detect.launch; pkill -9 -f detector_node; sleep 3
ps -eo pcpu,comm --sort=-pcpu | head -3     # 必须只剩 gnome-shell 之类
```

**同时**：单次 `time.perf_counter()` 测 20 次迭代在 8 核 VM 上抖动可达 ±30%。
**取 6~8 组、每组 30 次，报 min 和 median**，别报单次均值。

---

## 坑 11：onnxruntime 默认线程数让推理慢一倍（PC 端基线）

记录日期：2027-01-01。环境：Windows 11 + i5-14600KF（20 逻辑核）+ onnxruntime 1.32.0。

**现象**：想给板上准备一个纯净的 ONNX 基线，结果换过去比 ultralytics 还慢——前向 58 ms，
而 ultralytics 的 `predict()` 只要 30 ms。直觉完全反了：轻量运行时怎么会更慢？

**根因**：`onnxruntime` 不传 `SessionOptions` 时，`intra_op_num_threads` 默认取**逻辑核数**。
单个 640×640 的卷积层数据量喂不满 20 个线程，多出来的线程全在抢内存带宽，同步与上下文切换开销
盖过并行收益。同一张输入只改这一个参数：

| intra_op 线程 | 前向均值 |
|---|---|
| **默认（=20 逻辑核）** | **58.4 ms** |
| 1 | 84.7 ms |
| 2 | 49.1 ms |
| 4 | 31.1 ms |
| **8** | **29.1 ms** |
| 20（显式开满） | 67.6 ms |

**8 线程最快，开满 20 线程比 4 线程还慢一倍。**

图优化档位有同样的落差，默认档位不是最快：

| 图优化等级 | 前向均值 |
|---|---|
| `ORT_DISABLE_ALL` | 55.9 ms |
| `ORT_ENABLE_BASIC` | 52.6 ms |
| `ORT_ENABLE_EXTENDED` | 42.1 ms |
| **`ORT_ENABLE_ALL`** | **34.6 ms** |

**修法**：`ros2_ws/src/uav_detector/uav_detector/core.py` 的 `OnnxBackend` 已内置自适应，
默认取 `min(8, 逻辑核数 / 2)` 并显式开到 `ORT_ENABLE_ALL`：

```python
so = ort.SessionOptions()
so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
so.intra_op_num_threads = min(8, max(1, (os.cpu_count() or 4) // 2))
so.inter_op_num_threads = 1
```

需要覆盖时传 `num_threads=`。注意这个坑**只影响 PC/x86 端**，上板后走 rknnlite 不吃这套配置；
但「以为核越多越快」这个直觉误区在板端同样成立（NPU 三核不是无脑全开就最快，要实测）。

**检查手段**：`tools/probe_onnx.py` 扫一遍线程数和图优化档位，直接看出哪档最快，
不要凭感觉配。改完必须验证数值没变——`tools/verify_onnx_equiv.py` 对比新旧配置的输出：

```
输出张量最大绝对差 : 0.000e+00
检测结果不一致的图 : 0 / 12
```

换执行配置只该影响速度，差一点都算改错。

**顺带一个教训**：以上数字是**在 100 代训练同时占满 CPU/GPU 的情况下测的**，
同一配置两轮测 ultralytics CPU 分别得到 30.3 ms 和 36.1 ms，差 19%。
这跟坑 10 是同一类错误——**测性能时机器上不能有别的东西在跑**。
任何要写进文档或简历的精确数字，必须在机器空闲时重测。


