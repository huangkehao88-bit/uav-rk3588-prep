#!/usr/bin/env python3
"""onnxruntime 逐算子耗时（CPU 侧）—— eval_perf 在模拟器里用不了时的替代方案。

为什么需要它：`rknn.eval_perf()` 在 RKNN-Toolkit2 2.5.0 的模拟器环境下直接报
"Not support in simulator environment"，所以**板子没到时拿不到 NPU 逐层耗时**。
但"哪一层吃时间"这个问题的形状在 CPU 和 NPU 上大体一致（都是 conv 堆叠 + 上采样 +
检测头），CPU 侧的相对占比足以指导优化方向，只是绝对值不能引用。

    python ort_profile.py --onnx yolo11n_640_split.onnx --top 12
"""
from __future__ import annotations

import argparse
import collections
import json
import tempfile
from pathlib import Path

import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onnx", required=True)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--iters", type=int, default=5)
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args()

    import onnxruntime as ort

    so = ort.SessionOptions()
    so.enable_profiling = True
    so.profile_file_prefix = str(Path(tempfile.gettempdir()) / "ortprof")
    sess = ort.InferenceSession(args.onnx, so, providers=["CPUExecutionProvider"])
    name = sess.get_inputs()[0].name
    x = np.random.rand(1, 3, args.imgsz, args.imgsz).astype(np.float32)

    for _ in range(2):                       # 预热
        sess.run(None, {name: x})
    for _ in range(args.iters):
        sess.run(None, {name: x})
    prof_path = Path(sess.end_profiling())

    events = json.loads(prof_path.read_text())
    per_op: dict[str, float] = collections.defaultdict(float)
    per_node: dict[str, float] = collections.defaultdict(float)
    for e in events:
        if e.get("cat") != "Node":
            continue
        dur = float(e.get("dur", 0)) / 1000.0        # us → ms
        # CPU EP 把算子名放在 args 里，name 字段是 "<节点名>_kernel_time"
        args_ = e.get("args") or {}
        op = args_.get("op_name") or e.get("op_name") or "?"
        per_op[op] += dur
        node = str(e.get("name", "?")).replace("_kernel_time", "")
        per_node[node] += dur

    total = sum(per_op.values())
    print(f"总耗时 {total:.1f} ms（{args.iters} 次推理合计，CPU）\n")
    print(f"{'算子':<22}{'耗时 ms':>10}{'占比':>8}")
    for op, ms in sorted(per_op.items(), key=lambda kv: -kv[1])[:args.top]:
        print(f"{op:<22}{ms:>10.1f}{ms/total*100:>7.1f}%")

    print("\n单个节点里最慢的几个（看是哪一段网络）：")
    for n, ms in sorted(per_node.items(), key=lambda kv: -kv[1])[:6]:
        print(f"  {n[:60]:<60}{ms:>8.1f} ms")

    prof_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
