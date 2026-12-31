# 部署对比表（边跑边填）

第 2 周的产出就填在这张表里。**模拟器的延迟一定标「模拟器」**，别和板端数字混在一栏。

## 环境自检记录（2026-12-31，VMware Ubuntu 22.04 虚拟机）

环境：8 vCPU / 7.7 GB / 根分区 59 G（已扩容）/ 内核 6.8.0-40；无 GPU，仅作构建机。

| 组件 | 版本 | 状态 |
|---|---|---|
| rknn-toolkit2 | 2.5.0 | OK |
| torch（CPU 轮子） | 2.4.0+cpu | OK（避免 CUDA 版多拉 3 GB） |
| numpy / onnx / onnxruntime / opencv | 1.26.4 / 1.16.1 / 1.18.1 / 4.10.0 | OK（按 rknn 约束锁版本） |
| ROS2 Humble Desktop + cv_bridge + mavros | humble | OK（`ros2 CLI ok`） |
| aarch64 交叉编译 | gcc 11.4.0 | OK |
| `verify_env.sh` | — | 就绪 20 项 / 缺失 4 项（ultralytics、系统 torch、ardupilot 源码与 sim_vehicle，均为可选） |

**转换链路冒烟测试**（极小的自造 CNN：Conv→Relu→GAP→Gemm，输入 1×3×64×64，opset 12，12 张随机校准图）：

| 项 | 值 |
|---|---|
| 量化 | INT8（asymmetric_quantized-8） |
| RKNN 体积 | 0.041 MB |
| 与 onnxruntime fp32 余弦相似度 | **0.999977** |
| 模拟器单次推理 | 0.45 ms（10 次均值，**不可当板端延迟**） |
| 结论 | 转换 + 量化 + 模拟器推理 + 精度比对四步全通，工具链可用 |

网络踩坑（记下来，换机器会复现）：阿里云 apt 源在这台机器上几乎不可用（个位数 KB/s）、清华源只解析到 IPv6 而 VMware NAT 只有 IPv4、ROS 官方 GPG key 已过期（需从 `keyserver.ubuntu.com` 取 `C1CF6E31E6BADE8868B172B4F42ED6FBAB17C654` 的刷新版）。现用：apt → 华为云，pip → 华为云，ROS2 → 中科大，ArduPilot → Gitee 镜像。

## 真模型链路验证（2026-12-31，无硬件，全在虚拟机上跑）★★★★★

**这条是当前最有价值的结果**：无人机和 RK3588 都还没到，但「YOLO 权重 → ONNX → 拆输出头 → RKNN INT8 → ROS2 节点」已经全部跑通并量化过精度损失。

### 模型与转换

| 项 | 值 |
|---|---|
| 基础模型 | yolo11n（ultralytics 8.4.268 导出，COCO 预训练，未微调） |
| 参数量 / 计算量 | 2.62 M / 6.5 GFLOPs |
| ONNX | opset 12，输入 1×3×640×640，输出 (1, 84, 8400) → **拆成 (1,4,8400)+(1,80,8400)** |
| RKNN | INT8（asymmetric_quantized-8），rk3588 |
| 体积 | ONNX 10.2 MB → **RKNN 4.69 MB** |
| 校准集 | coco128 前 128 张（原始 22 张版本结果相同，见下） |
| 工具链特殊处理 | `disable_rules=['seperate_conv_rs_split', 'fuse_exmatmul_add_mul_exsoftmax13_exmatmul_to_sdpa']` |

### 精度与成本（模拟器 / CPU，**不是板端数字**）

| 格式 | 框数（6 图） | 与 fp32 匹配 | 召回保持 | IoU 均值 | 余弦（张量） | 体积 | 延迟 |
|---|---|---|---|---|---|---|---|
| ONNX fp32（onnxruntime CPU） | 18 | 18/18 | 100% | 1.000 | 1.000 | 10.2 MB | 30.8 ms/帧 |
| RKNN fp16（不量化） | 18 | 18/18 | **100%** | 0.995+ | — | 7.26 MB | 模拟器，不可引用 |
| RKNN INT8（阈值 0.35） | 14 | 13 | 72.2% | 0.918 | 0.99887（真图 6 张） | 4.69 MB | 模拟器 183 ms（**不可引用**） |
| RKNN INT8（阈值 0.25） | 19 | 17 | 77.3% | 0.905 | 同上 | 同上 | 同上 |

**结论**：

1. 精度损失 100% 来自 INT8 量化，不是预处理/后处理写错（fp16 与 fp32 完全一致）；
2. 未经拆输出头时 **INT8 一个框都不出**（余弦仍有 0.9992）——坑最大的一处；
3. 剩下漏的是「分数本来就贴着 0.35 阈值」的边缘框，平均分数偏移仅 -0.013；扩校准集（22→128 张）无改善，说明是量化格点问题而非校准集代表性；
4. 板端策略：先 conf=0.25 评估，仍不够就用检测头 fp16 混合精度。

### ROS2 端到端（虚拟机，CPU onnx 后端）

| 指标 | 值 | 说明 |
|---|---|---|
| 节点拓扑 | `/image_source` → `/camera/image_raw` → `/detector_node` → `/detections`、`/detections/image` | 节点列表已验证 |
| 单帧推理（含 letterbox + NMS） | **35.9 ms**（28 帧均值 37.6 / 35.9 / 39.9 / 36.6） | CPU onnxruntime，非板端 |
| 检测节点吞吐 | **25–28 FPS** | 仅推理段 |
| `/detections` 实际频率 | 5.7 Hz | 受发布端带宽限制，见下 |
| `/camera/image_raw` 实际频率 | 3.4 Hz（目标 10 Hz） | 单帧 0.92 MB，reliable QoS 分片重传拖慢；改 best-effort 后改善 |
| 与官方 predict 对拍 | bus 5/5、zidane 3/3，IoU 0.970 / 0.986 | 验证自实现 letterbox + NMS 正确 |

踩到的四个坑（含现象、根因、修法、检查手段）单独成文：`docs/rk3588-deploy-traps.md`。

**还缺的一块**：以上用的是 COCO 地面视角图，不是无人机视角。等真实素材或 VisDrone 到位要重跑 `--det-compare`，因为域不匹配会直接反映在量化误差上。

## 模型与转换

| 项 | 值 |
|---|---|
| 基础模型 | yolo11n（或实际用的） |
| 训练/导出精度 | |
| ONNX opset | 12 |
| 输入尺寸 | 1×3×640×640 |
| 目标平台 | rk3588 |
| RKNN 版本 | v2.5.0 |
| 校准集 | N 张，来源： |

## 精度与成本

| 格式 | mAP50 | 检测框余弦相似度（vs fp32） | 体积 (MB) | 延迟 | 备注 |
|---|---|---|---|---|---|
| PyTorch fp32（GPU） | | — | | — | 训练侧基线 |
| ONNX fp32（CPU, onnxruntime） | | 1.000 | | | 转换正确性锚点 |
| RKNN float（无量化） | | | | | 只验能否构建 |
| RKNN int8（模拟器） | | | | 模拟器 xx ms（不可引用） | |
| RKNN int8（板端） | | | | **xx ms** | 真实数字 |

## 端到端（板端）

| 指标 | 值 | 测法 |
|---|---|---|
| 单帧推理 | ms | `rknnlite` / C++ demo 循环 100 次均值 |
| 到出框（含前后处理） | ms | 节点内 `perf_counter` |
| 端到端（相机 → 控制指令） | ms | 消息 stamp 差 |
| FPS | | `ros2 topic hz /detections` |
| 功耗 | W | 功率计，空载/满载各记一次 |
| 板卡温度 | ℃ | `cat /sys/class/thermal/thermal_zone0/temp`（满载 10 分钟后） |

## 结论（三句话，写给未来的自己）

1. 量化掉了多少精度、换来多少延迟：
2. 瓶颈在哪一层（`eval_perf` 的输出）：
3. 下一步该优化什么：
